from stix2 import MemoryStore, Filter
from rdflib import URIRef, Literal, RDF, RDFS, Namespace, BNode, SKOS
from build import get_graph, _xmlns as _XMLNS
import re
import string
import sys

owl = Namespace("http://www.w3.org/2002/07/owl#")
rdfs = Namespace("http://www.w3.org/2000/01/rdf-schema#")
d3fend = Namespace("http://d3fend.mitre.org/ontologies/d3fend.owl#")


# ATLAS descriptions carry Markdown links, mostly relative ([text](/techniques/...)).
# D3FEND definitions are plain text, so keep the link text and drop the target.
MD_LINK = re.compile(r"\[([^\]]+)\]\(\s*([^)\s]+)\s*\)")


def plain_text(s):
    return MD_LINK.sub(r"\1", s).strip()


def _print(*args):
    print(" ".join([str(a) for a in args]).rjust(80, " "))
    print()


# Parses data in stix-atlas.json and returns list of techniques with following annotations:
#   id: atlas id
#   superclasses: superclass, list of superclasses if not subtechnique
#   label: technique name
#   missing: is tech missing from d3fend graph
#   label_change: does tech's label need updating
#   deprecated: if tech is deprecated
#   revoked: if tech is revoked
#   revoked_by: tech revoked technique is revoked by
def get_stix_data(thesrc, graph):
    data = []
    query_results = thesrc.query(
        [
            Filter("external_references.source_name", "=", "mitre-atlas"),
            Filter("type", "=", "attack-pattern"),
        ]
    )
    superclasses_dict = generate_superclass(query_results, thesrc)
    for tech in query_results:
        deprecated = tech.get("x_mitre_deprecated", False)
        revoked = tech.get("revoked", False)
        atlas_id = next(
            (
                ref.get("external_id")
                for ref in tech["external_references"]
                if ref.get("source_name") == "mitre-atlas"
            ),
            None,
        )
        superclasses = superclasses_dict[atlas_id]
        atlas_uri = URIRef(_XMLNS + atlas_id)
        current_label = graph.value(atlas_uri, RDFS.label)
        label_change = False

        if current_label is not None:
            label_change = current_label.strip() != tech["name"] + " - ATLAS"

        revoked_by_id = ""
        if revoked:
            revoked_by_dict = get_revoked_by(thesrc)
            revoked_by = revoked_by_dict[tech["id"]]
            revoked_by_tech = [
                obj for obj in query_results if obj.get("id") == revoked_by
            ][0]
            revoked_by_id = next(
                (
                    ref.get("external_id")
                    for ref in revoked_by_tech["external_references"]
                    if ref.get("source_name") == "mitre-atlas"
                ),
                None,
            )

        entry = {
            "data": tech,
            "id": atlas_id,
            "superclasses": superclasses,
            "label": tech["name"],
            "missing": current_label is None,
            "label_change": label_change,
            "deprecated": deprecated,
            "revoked": revoked,
            "revoked_by": revoked_by_id,
        }
        data.append(entry)

    return data


def add_atlas_facts(graph):
    """
    Adds new ATLAS-related classes to the graph:
      - ATLASThing: a subclass of ExternalThreatModelThing
      - ATLASTactic: a subclass of ATLASThing
      - ATLASTechnique: a subclass of ATLASThing
    """
    # 1. Add ATLASThing
    if (d3fend["ATLASThing"], None, None) not in graph:
        graph.add((d3fend["ATLASThing"], RDF.type, owl.Class))
        graph.add((d3fend["ATLASThing"], RDFS.label, Literal("ATLAS Thing")))
        graph.add(
            (d3fend["ATLASThing"], RDFS.subClassOf, d3fend["ExternalThreatModelThing"])
        )

    # 2. Add ATLASTactic
    if (d3fend["ATLASTactic"], None, None) not in graph:
        graph.add((d3fend["ATLASTactic"], RDF.type, owl.Class))
        graph.add((d3fend["ATLASTactic"], RDFS.label, Literal("ATLAS Tactic")))
        # Assert that an ATLAS Tactic is a subclass of ATLASThing and Goal
        graph.add((d3fend["ATLASTactic"], RDFS.subClassOf, d3fend["ATLASThing"]))
        # Create an anonymous restriction: enabled-by some ATLASTechnique
        # Add definition and seeAlso
        graph.add(
            (
                d3fend["ATLASTactic"],
                d3fend["definition"],
                Literal(
                    "An ATLAS Tactic is a categorical classification of techniques within the "
                    "MITRE ATLAS™ framework, representing adversarial goals particular to "
                    "artificial intelligence systems. It also adapts MITRE ATT&CK® Enterprise "
                    "Matrix tactics by integrating machine learning concepts, thus capturing the "
                    "unique motives behind actions in AI-specific operations."
                ),
            )
        )
        graph.add(
            (
                d3fend["ATLASTactic"],
                RDFS.seeAlso,
                URIRef("https://atlas.mitre.org/tactics"),
            )
        )

    # 3. Add ATLASTechnique
    if (d3fend["ATLASTechnique"], None, None) not in graph:
        graph.add((d3fend["ATLASTechnique"], RDF.type, owl.Class))
        graph.add((d3fend["ATLASTechnique"], RDFS.label, Literal("ATLAS Technique")))
        # Assert that an ATLAS Technique is a subclass of ATLASThing
        graph.add((d3fend["ATLASTechnique"], RDFS.subClassOf, d3fend["ATLASThing"]))
        # Add definition and seeAlso
        graph.add(
            (
                d3fend["ATLASTechnique"],
                d3fend["definition"],
                Literal(
                    "An ATLAS Technique is an action conducted by adversaries to accomplish "
                    "tactical goals within the context of artificial intelligence systems. These "
                    "techniques articulate both 'how' adversaries execute these actions to reach "
                    "their objectives and 'what' outcomes are achieved from these maneuvers."
                ),
            )
        )
        graph.add(
            (
                d3fend["ATLASTechnique"],
                RDFS.seeAlso,
                URIRef("https://atlas.mitre.org/techniques"),
            )
        )

    # 4. Add ATLASMitigation
    # if (d3fend["ATLASMitigation"], None, None) not in graph:
    #     graph.add((d3fend["ATLASMitigation"], RDF.type, owl.Class))
    #     graph.add((d3fend["ATLASMitigation"], RDFS.label, Literal("ATLAS Mitigation")))
    #     # Declare ATLASMitigation as a subclass of ATLASThing.
    #     graph.add((d3fend["ATLASMitigation"], RDFS.subClassOf, d3fend["ATLASThing"]))
    #     # Create an anonymous restriction: semantic-relation some DefensiveTechnique.
    #     restriction3 = BNode()
    #     graph.add((restriction3, RDF.type, owl.Restriction))
    #     graph.add((restriction3, owl.onProperty, d3fend["semantic-relation"]))
    #     graph.add((restriction3, owl.someValuesFrom, d3fend["DefensiveTechnique"]))
    #     graph.add((d3fend["ATLASMitigation"], RDFS.subClassOf, restriction3))
    #     # Add definition and seeAlso.
    #     graph.add(
    #         (
    #             d3fend["ATLASMitigation"],
    #             d3fend["definition"],
    #             Literal(
    #                 "ATLAS mitigations represent security concepts and classes of technologies "
    #                 "that can be used to prevent a technique or sub-technique from being "
    #                 "successfully executed."
    #             ),
    #         )
    #     )
    #     graph.add(
    #         (
    #             d3fend["ATLASMitigation"],
    #             RDFS.seeAlso,
    #             URIRef("https://atlas.mitre.org/mitigations"),
    #         )
    #     )


# Adds deprecated annotations to techniques in d3fend graph
def add_deprecated(graph, tech):
    tech = tech["data"]
    atlas_id = next(
        (
            ref.get("external_id")
            for ref in tech["external_references"]
            if ref.get("source_name") == "mitre-atlas"
        ),
        None,
    )
    atlas_uri = URIRef(_XMLNS + atlas_id)
    new = 0

    if (None, None, Literal(atlas_id)) in graph:
        deprecated_property = graph.value(atlas_uri, owl.deprecated)
        # Check if tech already has deprecated annotations
        if deprecated_property is None:
            new = 1
            # Add a triple indicating deprecation
            graph.add((atlas_uri, owl.deprecated, Literal(True)))
            graph.add(
                (atlas_uri, rdfs.comment, Literal(plain_text(tech["description"].split("\n")[0])))
            )
    return new


# Adds revoked annotations to techniques in d3fend graph
def add_revoked(graph, tech):
    revoked_by = tech["revoked_by"]
    tech = tech["data"]
    atlas_id = next(
        (
            ref.get("external_id")
            for ref in tech["external_references"]
            if ref.get("source_name") == "mitre-atlas"
        ),
        None,
    )
    atlas_uri = URIRef(_XMLNS + atlas_id)
    new = 0

    if (None, None, Literal(atlas_id)) in graph:
        revoked_property = graph.value(atlas_uri, owl.deprecated)
        # Check if tech already has revoked annotations
        if revoked_property is None:
            new = 1
            # Add a triple indicating deprecation
            graph.add((atlas_uri, rdfs.seeAlso, Literal(revoked_by)))
            graph.add((atlas_uri, owl.deprecated, Literal(True)))
            graph.add(
                (
                    atlas_uri,
                    rdfs.comment,
                    Literal(f"This technique has been revoked by {revoked_by}"),
                )
            )
    return new


# Returns a dictionary of which technique was revoked by another technique
# Parses relationship objects in stix-atlas.json
def get_revoked_by(thesrc):
    revoked_by = {}
    relationships = thesrc.query(
        [
            Filter("type", "=", "relationship"),
            Filter("relationship_type", "=", "revoked-by"),
        ]
    )
    for relationship in relationships:
        revoked_by[relationship.source_ref] = relationship.target_ref

    return revoked_by


# Returns a dictionary of superclasses for each technique
# If subtechnique, superclass is just parent technique
# If technique, superclass is tactic or list of tactics
def generate_superclass(all_techniques, thesrc):
    superclass = {}

    # Query to retrieve all tactics from the source
    tactics = thesrc.query(
        [
            Filter("external_references.source_name", "=", "mitre-atlas"),
            Filter("type", "=", "x-mitre-tactic"),
        ]
    )

    # Create a dictionary to map tactic short names to their IDs
    tactic_dict = {}
    for tactic in tactics:
        # Assume each tactic has one or more external_references and has a property x_mitre_shortname
        shortname = tactic["x_mitre_shortname"]
        for ref in tactic["external_references"]:
            if ref.get("source_name") == "mitre-atlas":
                tactic_dict[shortname] = {
                    "data": tactic,
                    "name": ref.get("external_id"),
                }

    for tech in all_techniques:
        atlas_id = next(
            (
                ref.get("external_id")
                for ref in tech["external_references"]
                if ref.get("source_name") == "mitre-atlas"
            ),
            None,
        )
        if atlas_id:
            # Check if it is a subtechnique
            if tech.get("x_mitre_is_subtechnique", False):
                # Parent technique's ID is part of the atlas_id for subtechniques
                superclass[atlas_id] = (
                    atlas_id.split(".")[0] + "." + atlas_id.split(".")[1]
                )
            else:
                # List to hold all superclasses for this technique
                classes = []
                # Iterate over kill chain phases
                for obj in tech["kill_chain_phases"]:
                    name = str(
                        "ATLAS "
                        + string.capwords(obj["phase_name"].replace("-", " "))
                        + " Technique"
                    ).replace(" ", "")
                    fixed_name = name.replace("ATLASAi", "ATLASAI")
                    classes.append(fixed_name)
                    superclass[atlas_id] = classes

    return superclass


# Adds missing techniques to ttl file
def add_to_ttl(tech, graph):
    # 3 cases:
    # Not deprecated or revoked: add class, label, attack-id, subClassOf
    # Deprecated: add class, label, attack-id, subclassOf, owl:deprecated true
    # Revoked: add class, label, attack-id, subClassOf, owl:deprecated true, rdfs:seeAlso revoked_by_technique
    # Have not seen any cases of deprecated & revoked

    name = tech["label"]
    mod_label = name + " - ATLAS"
    pref_label = name
    atlas_id = tech["id"]
    subclass = tech["superclasses"]
    revoked_by = tech["revoked_by"]
    subtechnique = tech["data"].get("x_mitre_is_subtechnique", False)
    atlas_uri = URIRef(_XMLNS + atlas_id)
    key = ""

    if tech["deprecated"]:
        graph.add((atlas_uri, RDF.type, owl.Class))
        graph.add((atlas_uri, RDFS.label, Literal(mod_label)))
        graph.add((atlas_uri, SKOS.prefLabel, Literal(pref_label)))
        if subtechnique:
            graph.add((atlas_uri, RDFS.subClassOf, d3fend[subclass]))
        else:
            # Handle multiple superclasses
            for subclass_of in subclass:
                graph.add((atlas_uri, RDFS.subClassOf, d3fend[subclass_of]))
        graph.add((atlas_uri, d3fend["attack-id"], Literal(atlas_id)))
        graph.add((atlas_uri, owl.deprecated, Literal(True)))
        graph.add(
            (
                atlas_uri,
                rdfs.comment,
                Literal(plain_text(tech["data"]["description"])),
            )
        )
        key = "missing_deprecated"

    elif tech["revoked"]:
        graph.add((atlas_uri, RDF.type, owl.Class))
        graph.add((atlas_uri, RDFS.label, Literal(mod_label)))
        graph.add((atlas_uri, SKOS.prefLabel, Literal(pref_label)))
        if subtechnique:
            graph.add((atlas_uri, RDFS.subClassOf, d3fend[subclass]))
        else:
            for subclass_of in subclass:
                graph.add((atlas_uri, RDFS.subClassOf, d3fend[subclass_of]))
        graph.add((atlas_uri, d3fend["attack-id"], Literal(atlas_id)))
        graph.add((atlas_uri, owl.deprecated, Literal(True)))
        graph.add((atlas_uri, rdfs.seeAlso, Literal(revoked_by)))
        graph.add(
            (
                atlas_uri,
                rdfs.comment,
                Literal(f"This technique has been revoked by {revoked_by}"),
            )
        )
        key = "missing_revoked"

    else:
        graph.add((atlas_uri, RDF.type, owl.Class))
        graph.add((atlas_uri, RDFS.label, Literal(mod_label)))
        graph.add((atlas_uri, SKOS.prefLabel, Literal(pref_label)))
        graph.add(
            (
                atlas_uri,
                RDFS.seeAlso,
                URIRef("https://atlas.mitre.org/techniques/" + atlas_id),
            )
        )
        if subtechnique:
            graph.add((atlas_uri, RDFS.subClassOf, d3fend[subclass]))
        else:
            for subclass_of in subclass:
                graph.add((atlas_uri, RDFS.subClassOf, d3fend[subclass_of]))
        graph.add((atlas_uri, d3fend["attack-id"], Literal(atlas_id)))
        key = "missing_neither"
    return key


def update_definition(graph, tech):
    tech = tech["data"]
    atlas_id = next(
        (
            ref.get("external_id")
            for ref in tech["external_references"]
            if ref.get("source_name") == "mitre-atlas"
        ),
        None,
    )
    atlas_uri = URIRef(_XMLNS + atlas_id)
    new = 0

    if (None, None, Literal(atlas_id)) in graph:

        def_property = graph.value(atlas_uri, d3fend["definition"])
        incoming_def = plain_text(tech["description"])

        # Add definition if missing; update if it differs
        if def_property is None:
            new = 1
            graph.add(
                (
                    atlas_uri,
                    d3fend["definition"],
                    Literal(incoming_def),
                )
            )
        elif str(def_property).strip() != incoming_def:
            new = 1
            graph.remove((atlas_uri, d3fend["definition"], def_property))
            graph.add(
                (
                    atlas_uri,
                    d3fend["definition"],
                    Literal(incoming_def),
                )
            )
    return new


# Re-syncs tactic superclasses of an existing technique with the STIX
# kill_chain_phases, mirroring ensure_superclasses in update_attack.py
def ensure_superclasses(graph, tech):
    atlas_uri = URIRef(_XMLNS + tech["id"])
    if tech["data"].get("x_mitre_is_subtechnique", False):
        desired = {d3fend[tech["superclasses"]]}
    else:
        desired = {d3fend[s] for s in tech["superclasses"]}
    for target in desired:
        graph.add((atlas_uri, RDFS.subClassOf, target))
    for obj in list(graph.objects(atlas_uri, RDFS.subClassOf)):
        name = str(obj).split("#")[-1]
        if (
            isinstance(obj, URIRef)
            and name.startswith("ATLAS")
            and name.endswith("Technique")
            and name != "ATLASTechnique"
            and obj not in desired
        ):
            graph.remove((atlas_uri, RDFS.subClassOf, obj))


# Marks ATLAS techniques that the STIX bundle no longer contains as
# owl:deprecated. ATLAS drops moved or removed techniques from the bundle
# without revoked/x_mitre_deprecated markers or revoked-by relationships
# (mitre-atlas/atlas-data#33), so absence is the only signal.
def deprecate_removed(graph, data, atlas_version):
    present = {tech["id"] for tech in data}
    new = 0
    for atlas_uri, atlas_id in list(graph.subject_objects(d3fend["attack-id"])):
        atlas_id = str(atlas_id)
        if (
            not atlas_id.startswith("AML.T")
            or atlas_id.startswith("AML.TA")
            or atlas_id in present
            or graph.value(atlas_uri, owl.deprecated) is not None
        ):
            continue
        graph.add((atlas_uri, owl.deprecated, Literal(True)))
        graph.add(
            (
                atlas_uri,
                rdfs.comment,
                Literal(
                    "This technique is no longer in the ATLAS STIX data "
                    f"as of v{atlas_version}."
                ),
            )
        )
        new += 1
    return new


# Returns the name of the per-tactic technique class, e.g.
# "AI Attack Adaptation" -> ATLASAIAttackAdaptationTechnique
def tactic_technique_class(tactic_name):
    tech_name = str("ATLAS" + string.capwords(tactic_name) + " Technique").replace(
        " ", ""
    )
    return URIRef(_XMLNS + tech_name.replace("ATLASAi", "ATLASAI"))


# Folds any stale per-tactic technique class (one whose enables restriction
# targets tactic_uri but whose name no longer matches the tactic's current
# name, e.g. after a tactic rename) into the current class, so only one
# class per tactic remains.
def fold_stale_tactic_technique(graph, tactic_uri, current_uri):
    for restriction in list(graph.subjects(owl.someValuesFrom, tactic_uri)):
        if (restriction, owl.onProperty, d3fend["enables"]) not in graph:
            continue
        for stale in list(graph.subjects(RDFS.subClassOf, restriction)):
            name = str(stale).split("#")[-1]
            if (
                stale == current_uri
                or not name.startswith("ATLAS")
                or not name.endswith("Technique")
            ):
                continue
            for s, p in list(graph.subject_predicates(stale)):
                graph.remove((s, p, stale))
                graph.add((s, p, current_uri))
            for p, o in list(graph.predicate_objects(stale)):
                graph.remove((stale, p, o))
                if isinstance(o, BNode):
                    graph.remove((o, None, None))
            _print("Removed stale tactic technique class:", name)


def update_and_add(graph, data, thesrc, atlas_version):
    # If tech is missing, add it to d3fend-protege.atlas.ttl
    # Else, handle if technique has recently become deprecated, revoked, or has an updated label

    counters = {
        "missing": 0,
        "missing_deprecated": 0,
        "missing_revoked": 0,
        "missing_neither": 0,
        "recently_deprecated": 0,
        "recently_revoked": 0,
        "label_change": 0,
        "removed_deprecated": 0,
    }

    for tech in data:
        if tech["missing"]:
            key = add_to_ttl(tech, graph)
            counters["missing"] += 1
            counters[key] += 1
        else:
            ensure_superclasses(graph, tech)
            if tech["deprecated"]:
                new = add_deprecated(graph, tech)
                counters["recently_deprecated"] += new
            elif tech["revoked"]:
                new = add_revoked(graph, tech)
                counters["recently_revoked"] += new
            elif tech["label_change"]:
                atlas_uri = URIRef(_XMLNS + tech["id"])
                current_label = graph.value(atlas_uri, RDFS.label)
                if current_label is not None:
                    graph.remove((atlas_uri, RDFS.label, current_label))
                graph.add((atlas_uri, RDFS.label, Literal(tech["label"] + " - ATLAS")))
                graph.set((atlas_uri, SKOS.prefLabel, Literal(tech["label"])))
                counters["label_change"] += 1
        update_definition(graph, tech)

    counters["removed_deprecated"] = deprecate_removed(graph, data, atlas_version)

    # Add tactics to graph
    for tactic in thesrc.query(
        [
            Filter("external_references.source_name", "=", "mitre-atlas"),
            Filter("type", "=", "x-mitre-tactic"),
        ]
    ):
        atlas_id = next(
            (
                ref.get("external_id")
                for ref in tactic["external_references"]
                if ref.get("source_name") == "mitre-atlas"
            ),
            None,
        )
        tactic_uri = URIRef(_XMLNS + atlas_id)
        if (tactic_uri, None, None) in graph and graph.value(
            tactic_uri, SKOS.prefLabel
        ) != Literal(tactic["name"]):
            graph.set((tactic_uri, RDFS.label, Literal(tactic["name"] + " - ATLAS")))
            graph.set((tactic_uri, SKOS.prefLabel, Literal(tactic["name"])))
        if (tactic_uri, None, None) in graph and str(
            graph.value(tactic_uri, d3fend["definition"])
        ).strip() != plain_text(tactic["description"]):
            graph.set(
                (
                    tactic_uri,
                    d3fend["definition"],
                    Literal(plain_text(tactic["description"])),
                )
            )
        if (tactic_uri, None, None) not in graph:
            graph.add((tactic_uri, RDF.type, owl.Class))
            graph.add((tactic_uri, RDF.type, owl.NamedIndividual))
            graph.add((tactic_uri, RDF.type, d3fend["OffensiveTactic"]))
            graph.add((tactic_uri, RDFS.label, Literal(tactic["name"] + " - ATLAS")))
            graph.add((tactic_uri, SKOS.prefLabel, Literal(tactic["name"])))
            graph.add((tactic_uri, RDFS.subClassOf, d3fend["ATLASTactic"]))
            graph.add((tactic_uri, RDFS.subClassOf, d3fend["OffensiveTactic"]))
            graph.add(
                (
                    tactic_uri,
                    d3fend["definition"],
                    Literal(plain_text(tactic["description"])),
                )
            )
            graph.add((tactic_uri, d3fend["attack-id"], Literal(atlas_id)))
            graph.add(
                (
                    tactic_uri,
                    RDFS.seeAlso,
                    URIRef("https://atlas.mitre.org/tactics/" + atlas_id),
                )
            )
        tactic_technique_uri = tactic_technique_class(tactic["name"])
        if (tactic_technique_uri, None, None) not in graph:
            graph.add((tactic_technique_uri, RDF.type, owl.Class))
            graph.add(
                (
                    tactic_technique_uri,
                    RDFS.label,
                    Literal(f"{tactic['name']} Technique - ATLAS"),
                )
            )
            graph.add(
                (
                    tactic_technique_uri,
                    SKOS.prefLabel,
                    Literal(f"{tactic['name']} Technique"),
                )
            )
            graph.add((tactic_technique_uri, RDFS.subClassOf, d3fend["ATLASTechnique"]))
            enables = BNode()
            graph.add((enables, RDF.type, owl.Restriction))
            graph.add((enables, owl.onProperty, d3fend["enables"]))
            graph.add((enables, owl.someValuesFrom, d3fend[atlas_id]))
            graph.add((tactic_technique_uri, RDFS.subClassOf, enables))
        fold_stale_tactic_technique(graph, tactic_uri, tactic_technique_uri)

    # Add mitigations to graph
    # for mitigation in thesrc.query(
    #     [
    #         Filter("external_references.source_name", "=", "mitre-atlas"),
    #         Filter("type", "=", "course-of-action"),
    #     ]
    # ):
    #     atlas_id = next(
    #         (
    #             ref.get("external_id")
    #             for ref in mitigation["external_references"]
    #             if ref.get("source_name") == "mitre-atlas"
    #         ),
    #         None,
    #     )
    # mitigation_uri = URIRef(_XMLNS + atlas_id)

    # relations = thesrc.relationships(
    #     mitigation["id"], "mitigates", source_only=True
    # )
    # mitigates_techs = [
    #     tech
    #     for tech in thesrc.query(
    #         [Filter("id", "in", [rel.target_ref for rel in relations])]
    #     )
    # ]
    # mitigates = [
    #     next(
    #         (
    #             ref.get("external_id")
    #             for ref in tech["external_references"]
    #             if ref.get("source_name") == "mitre-atlas"
    #         ),
    #         None,
    #     )
    #     for tech in mitigates_techs
    # ]

    # if (mitigation_uri, None, None) not in graph:
    #     graph.add((mitigation_uri, RDF.type, owl.NamedIndividual))
    #     graph.add((mitigation_uri, RDF.type, d3fend["ATLASMitigation"]))
    #     graph.add((mitigation_uri, RDFS.label, Literal(mitigation["name"])))
    #     graph.add(
    #         (
    #             mitigation_uri,
    #             d3fend["definition"],
    #             Literal(mitigation["description"].split("\n")[0]),
    #         )
    #     )
    #     graph.add((mitigation_uri, d3fend["attack-id"], Literal(atlas_id)))
    #     graph.add(
    #         (
    #             mitigation_uri,
    #             RDFS.seeAlso,
    #             URIRef("https://atlas.mitre.org/mitigations/" + atlas_id),
    #         )
    #     )

    #     for tech_atlas_id in mitigates:
    #         graph.add((mitigation_uri, d3fend["related"], d3fend[tech_atlas_id]))

    return counters


# Applies plain_text to every ATLAS definition already in the graph,
# including techniques no longer in the STIX bundle, whose definitions
# update_definition can't refresh.
def plain_text_atlas_definitions(graph):
    changed = 0
    for atlas_uri, atlas_id in list(graph.subject_objects(d3fend["attack-id"])):
        if not str(atlas_id).startswith("AML."):
            continue
        for prop in (d3fend["definition"], rdfs.comment):
            for value in list(graph.objects(atlas_uri, prop)):
                cleaned = plain_text(str(value))
                if cleaned != str(value).strip():
                    graph.remove((atlas_uri, prop, value))
                    graph.add((atlas_uri, prop, Literal(cleaned)))
                    changed += 1
    return changed


def main(do_counters=True, ATLAS_VERSION="4.6.0"):

    src = MemoryStore()
    src.load_from_file("data/stix-atlas.json")
    d3fend_graph = get_graph(filename="src/ontology/d3fend-protege.updates.ttl")

    add_atlas_facts(d3fend_graph)

    data = get_stix_data(src, d3fend_graph)  # parse stix data
    counters = update_and_add(
        d3fend_graph, data, src, ATLAS_VERSION
    )  # add new techniques and modify current ones
    plain_text_changed = plain_text_atlas_definitions(d3fend_graph)

    d3fend_graph.serialize(
        destination="src/ontology/d3fend-protege.updates.ttl", format="turtle"
    )

    if do_counters:
        # Print some stats
        _print("Valid ATLAS ids found in stix document:", len(data))
        _print("Valid ATLAS ids missing from D3FEND graph:", counters["missing"])
        _print(
            "Valid Deprecated ATLAS ids missing from D3FEND graph:",
            counters["missing_deprecated"],
        )
        _print(
            "Valid Revoked ATLAS ids missing from D3FEND graph:",
            counters["missing_revoked"],
        )
        _print(
            "Recently Deprecated ATLAS ids in D3FEND graph:",
            counters["recently_deprecated"],
        )
        _print(
            "Recently Revoked ATLAS ids in D3FEND graph:", counters["recently_revoked"]
        )
        _print(
            "Valid ATLAS ids in graph that needed label change in graph:",
            counters["label_change"],
        )
        _print(
            "ATLAS ids in graph no longer in stix document, now deprecated:",
            counters["removed_deprecated"],
        )
        _print(
            "ATLAS definitions with Markdown links made plain text:",
            plain_text_changed,
        )


if __name__ == "__main__":
    version = sys.argv[1]
    main(do_counters=True, ATLAS_VERSION=version)
