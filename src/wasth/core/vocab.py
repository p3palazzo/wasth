"""Verificações que envolvem várias fichas de Concept ao mesmo tempo.

O módulo só depende dos atributos `id`, `broader`, `relation`, `mapping`,
`narrower`, `bibliographic_citation` e `title` dos conceitos (e de
`ref.refid`), de modo que funciona igualmente com fichas lidas de
arquivos, de um banco de dados ou de qualquer outro suporte.
"""

from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from typing import Self

from arqtrad_schema.datamodel.arqtrad_schema_pydantic import (
    NarrowerConceptReference,
    SkosBroaderRelation,
)
from rdflib import Graph

from wasth.models import Concept

from .rdf_tools import build_vocabulary_graph, narrower_predicate


# --------------------------------------------------------------------------------------------------
# Modelo do vocabulário
# --------------------------------------------------------------------------------------------------
@dataclass
class Vocabulary:
    """Modelo do vocabulário controlado, contém dicionário de conceitos, grafo e lista de erros."""

    concepts: dict[str, Concept]
    load_errors: list[tuple[str, str]] = field(default_factory=list)
    graph: Graph = field(default_factory=Graph)

    @classmethod
    def from_concepts(cls, models: list[Concept]) -> Self:
        """Inicializa o Vocabulário a partir de uma lista de objetos Conceito."""
        concepts: dict = {}
        load_errors = []
        for concept in models:
            if concepts.get(concept.id):
                load_errors.append((concept.id, "Identificador repetido."))
            else:
                concepts[concept.id] = concept
        graph = build_vocabulary_graph(concepts)
        return cls(concepts=concepts, graph=graph, load_errors=load_errors)

    def check(self) -> list[tuple[str, str]]:
        """Retorna uma lista de problemas legíveis (vazia = vocabulário íntegro).

        :param self: O próprio vocabulário.
        :return: Lista com mensagens de erro, se houver.
        :rtype: list[str]
        """
        problems = [(where, f": {msg}") for where, msg in self.load_errors]

        # Alvos inexistentes (mapping aponta para vocabulários externos: ignorado).
        for cid, c in self.concepts.items():
            for name, i, ref in c.iter_references():
                target = ref.refid
                if name != "mapping" and target not in self.concepts:
                    problems.append(
                        (cid, f"{name}[{i}] aponta para {target!r}, que não existe.")
                    )

        # Ciclos em broader.
        try:
            TopologicalSorter(self._broader_dict()).prepare()
        except CycleError as exc:
            problems.append(
                ("", f"Ciclo em `broader`: {' -> '.join(map(str, exc.args[1]))}")
            )
            return problems  # ancestors() abaixo assume ausência de ciclos

        for cid, c in self.concepts.items():
            relation_ids = c.relation_ids or set()
            # SKOS S27: related não pode ligar um conceito a seu ancestral/descendente.
            for other in relation_ids & self.concepts.keys():
                if other in self.hierarchy_up(
                    self.concepts[cid]
                ) or cid in self.hierarchy_up(self.concepts[other]):
                    problems.append(
                        (
                            cid,
                            f"""
                            `relation` com {other!r}, que é ancestral/descendente (viola SKOS S27).
                            """,
                        )
                    )
                # skos:related é simétrica.
                elif cid not in (self.concepts[other].relation_ids or set()):
                    problems.append((cid, f"`relation` com {other!r} não é recíproca."))

            # A descrição da classe exige citação bibliográfica.
            if not c.bibliographic_citation:
                problems.append((cid, "sem `bibliographic_citation`."))
        return problems

    def _broader_dict(self) -> dict[str, set[str]]:
        """Retorna um dicionário com cada id de conceito e os respetivos ancestrais."""
        broader_dict = {}
        for cid, c in self.concepts.items():
            if c.concept_type == "facet" or not c.broader_ids:
                continue
            broader_dict[cid] = set(c.broader_ids)
        return broader_dict

    def hierarchy_up(
        self, concept: Concept
    ) -> list[tuple[Concept, SkosBroaderRelation]]:
        """Constrói a árvore hierárquica de um conceito para cima usando os termos preferenciais.

        :param concept: Um conceito qualquer deste Vocabulário.
        :return: Uma lista contendo para cada nível hierárquico um Conceito e o tipo de relação que
        ele tem com o conceito inferior, se houver.
        :rtype: list[tuple[Concept, SkosBroaderRelation]] | None
        """
        tree: list[tuple[Concept, SkosBroaderRelation]] = []
        current = concept

        while current.broader_preferred:
            parent_refid, parent_match = current.broader_preferred
            parent = self.concepts[parent_refid]
            tree.append((parent, parent_match))
            current = parent

        return tree[::-1]

    def top_concepts(self) -> list[str]:
        """Retorna o conceito mais alto na árvore hierárquica de cada conceito."""
        return sorted(cid for cid, c in self.concepts.items() if not c.broader_ids)

    # ----------------------------------------------------- derived fields
    def with_derived_narrower(self) -> dict[str, Concept]:
        """Cópias dos conceitos com `narrower` calculado a partir de `broader`.

        Usa `model_copy(update=...)`, que não revalida; por isso é seguro
        mesmo com validate_assignment=True. Ao reexportar para Markdown,
        exclua `narrower` (é derivado, não deve ser gravado na ficha).
        """
        children: dict[str, list[NarrowerConceptReference]] = {}
        for child in self.concepts.values():
            for ref in child.broader or []:
                parent = ref.refid
                if parent in self.concepts:
                    children.setdefault(parent, []).append(
                        NarrowerConceptReference(
                            narrower_match=narrower_predicate(ref.broader_match),
                            refid=child.id,
                        )
                    )
        return {
            cid: c.model_copy(update={"narrower": children.get(cid) or None})
            for cid, c in self.concepts.items()
        }
