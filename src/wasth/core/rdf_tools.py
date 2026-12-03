"""Construção de um vocabulário a partir de várias fichas de Concept ao mesmo tempo.

O módulo só depende dos atributos `id`, `broader`, `relation`, `mapping`,
`narrower`, `bibliographic_citation` e `title` dos conceitos (e de
`models.ref_id`), de modo que funciona igualmente com fichas lidas de
arquivos, de um banco de dados ou de qualquer outro suporte.
"""

from functools import cache

from arqtrad_schema.datamodel.arqtrad_schema_pydantic import (
    SkosBroaderRelation,
    SkosMappingRelation,
    SkosNarrowerRelation,
    linkml_meta,
)
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, SKOS
from rich import print as rprint

from wasth.models import Concept

from .curie import expand_curie


# --------------------------------------------------------------------------------------------------
# Funções auxiliares
# --------------------------------------------------------------------------------------------------
def schema_namespaces() -> dict[str, Namespace]:
    prefixes = linkml_meta["prefixes"]
    return {
        p["prefix_prefix"]: Namespace(p["prefix_reference"]) for p in prefixes.values()
    }


namespaces = schema_namespaces()

VASCON = namespaces["vascon"]
ISO = namespaces["iso"]

BROADER_PREDICATES = {
    SkosBroaderRelation.broader: SKOS.broader,
    SkosBroaderRelation.generic: ISO.broaderGeneric,
    SkosBroaderRelation.partitive: ISO.broaderPartitive,
    SkosBroaderRelation.instantial: ISO.broaderInstantial,
}

NARROWER_PREDICATES = {
    SkosNarrowerRelation.narrower: SKOS.narrower,
    SkosNarrowerRelation.generic: ISO.narrowerGeneric,
    SkosNarrowerRelation.partitive: ISO.narrowerPartitive,
    SkosNarrowerRelation.instantial: ISO.narrowerInstantial,
}

MAPPING_PREDICATES = {
    SkosMappingRelation.exact: SKOS.exactMatch,
    SkosMappingRelation.close: SKOS.closeMatch,
    SkosMappingRelation.broad: SKOS.broadMatch,
    SkosMappingRelation.narrow: SKOS.narrowMatch,
    SkosMappingRelation.related: SKOS.relatedMatch,
}


def narrower_predicate(broader_predicate: SkosBroaderRelation) -> SkosNarrowerRelation:
    """Gera as categorias de descendentes a partir das categorias de ancestrais."""
    if broader_predicate is SkosBroaderRelation.broader:
        return SkosNarrowerRelation.narrower
    return SkosNarrowerRelation(broader_predicate.value)


@cache
def local_concept_uri(local_id: str) -> URIRef:
    """Obtém uma URI do Vocabulário de Arquitetura e Sistemas Construtivos Tradicionais a partir
    de um identificador local.

    :param local_id: Texto do identificador local.
    :return: URI completa para o objeto.
    :rtype: RDFLib.URIRef
    """
    if ":" in local_id:
        return URIRef(expand_curie(local_id))
    return URIRef(f"{str(VASCON)}{local_id}/")


def reference_id(reference) -> URIRef:
    """Resolve a URI completa de uma referência inserida nas fichas."""
    target = reference.refid
    id_type = reference.refid_type or "uri"

    match id_type:
        case "local":
            return local_concept_uri(target)
        case "uri" | "iri":
            return URIRef(expand_curie(target))
        case _:
            raise ValueError(
                f"{reference.refid_type!r} não é um tipo de referência válido."
            )


# --------------------------------------------------------------------------------------------------
# Construção do grafo
# --------------------------------------------------------------------------------------------------
def add_concept(graph: Graph, concept: Concept) -> None:
    """Insere os triplos de um conceito no grafo."""
    subject = local_concept_uri(concept.id)

    graph.add((subject, RDF.type, SKOS.Concept))
    graph.add((subject, SKOS.prefLabel, Literal(concept.title, lang="pt")))

    if concept.content:
        graph.add((subject, SKOS.scopeNote, Literal(concept.content, lang="pt")))

    if concept.description:
        graph.add((subject, SKOS.definition, Literal(concept.description, lang="pt")))

    for reference in concept.broader or []:
        parent = reference_id(reference)
        broader = reference.broader_match
        narrower = narrower_predicate(broader)
        broader_uri = BROADER_PREDICATES[broader]
        narrower_uri = NARROWER_PREDICATES[narrower]

        graph.add((subject, broader_uri, parent))
        graph.add((parent, narrower_uri, subject))

        if reference.broader_preferred:
            graph.add((subject, ISO.broaderPreferred, parent))

    for reference in concept.relation or []:
        related = reference_id(reference)

        graph.add((subject, SKOS.related, related))

    for reference in concept.mapping or []:
        external = reference_id(reference)

        graph.add((subject, MAPPING_PREDICATES[reference.mapping_match], external))


def build_vocabulary_graph(concepts: dict[str, Concept]) -> Graph:
    """Inicializa o grafo preenchendo-o com a lista de conceitos recebida."""
    graph = Graph()

    graph.bind("vascon", VASCON)
    graph.bind("skos", SKOS)
    graph.bind("iso", ISO)

    count = 0
    for concept in concepts.values():
        add_concept(graph, concept)
        count += 1
        rprint(
            f"{count}. [b]{concept.title}[/b] [dim]({concept.concept_type})[/dim] adicionado ao grafo."
        )

    return graph


def local_label(graph: Graph, uri: URIRef) -> str:
    """Tenta recuperar o nome preferencial do sujeito."""
    for language in LABEL_LANGUAGES:
        labels = graph.preferredLabel(uri, lang=language)

        if labels:
            return str(labels[0][1])

    labels = graph.preferred_label(uri)

    if labels:
        return str(labels[0][1])

    return uri.rsplit("/", 1)[-1]


def export_graphml(graph: Graph, file: Path) -> Path | None:
    nodes = set()
    edges = []

    for s, p, o in graph:
        if p in BROADER_PREDICATES.values():
            nodes.add(s)
            nodes.add(o)
            edges.append((o, s, str(p)))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
        '  <key id="label" for="node" attr.name="label" attr.type="string"/>',
        '  <key id="relation" for="edge" attr.name="relation" attr.type="string"/>',
        '  <graph id="vocabulary" edgedefault="directed">',
    ]

    for uri in sorted(nodes, key=str):
        label = xmlescape(local_label(graph, uri))
        lines.append(f'    <node id="{uri}"><data key="label">{label}</data></node>')

    for parent, child, relation in edges:
        lines.append(
            f'    <edge source="{parent}" target="{child}">'
            f'<data key="relation">{relation}</data></edge>'
        )

    lines.extend(
        [
            "  </graph>",
            "</graphml>",
        ]
    )

    file.write_text("\n".join(lines), encoding="utf-8")
