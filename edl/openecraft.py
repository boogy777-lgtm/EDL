"""Offline native OpenECraft adapter: preview routes and compare captured topology.

No network, project writes, inferred symbol mapping or second electrical solver.
Contract pinned to upstream 57bb9c303bafc174ba63d7be7f22de06f5fae842.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import networkx as nx

from .compiler import compile_documents
from .parser import EDLError, parse
from .model import Kind

UPSTREAM = "57bb9c303bafc174ba63d7be7f22de06f5fae842"


def require(condition, message):
    if not condition:
        raise EDLError(message)


def integer(value):
    return type(value) is int and value >= 0


def point(row):
    pair = (row["symbol"], row["pin"])
    require(all(map(integer, pair)), "INVALID_NATIVE_POINT")
    return pair


def pair(a, b):
    return tuple(sorted((a, b)))


def unique_index(rows, key):
    result = {}
    for row in rows:
        k = key(row)
        require(k not in result, f"DUPLICATE_NATIVE_KEY: {k}")
        result[k] = row
    return result


def prepare(ir, snapshot):
    require(snapshot["upstream"] == UPSTREAM, "UPSTREAM_CONTRACT_MISMATCH")
    require(ir.complete, "INCOMPLETE_EDL: resolve MOCK and gaps first")
    require(not ir.cables, "UNSUPPORTED_CABLE: no lossy conversion")
    require(not getattr(ir, "hierarchy", {}), "UNSUPPORTED_HIERARCHY")
    require(all(n.kind in ("pin", "port") for n in ir.nodes.values()), "UNSUPPORTED_JUNCTION")
    require(all(e.kind in (Kind.WIRE, Kind.INTERNAL) for e in ir.edges), "UNSUPPORTED_EDGE")
    pages = unique_index(snapshot["pages"], lambda p: p["full_name"])
    by_id = {}
    for page, data in pages.items():
        for s in data["symbols"]:
            require(integer(s["id"]) and s["id"] not in by_id, "DUPLICATE_OR_INVALID_SYMBOL_ID")
            by_id[s["id"]] = (page, s)
    bindings = snapshot["bindings"]
    require(set(bindings) == set(ir.nodes), "BINDING_COVERAGE: exact endpoint set required")
    mapped = {}
    occupied = set()
    refs = {}
    owners = defaultdict(set)
    native_tags = defaultdict(set)
    for name, binding in sorted(bindings.items()):
        pid = point(binding)
        require(pid[0] in by_id, f"UNKNOWN_SYMBOL: {name}")
        page, sym = by_id[pid[0]]
        require(page == binding["page"], f"PAGE_MISMATCH: {name}")
        require(pages[page]["kind"] == "schematic", f"NON_SCHEMATIC_PAGE: {page}")
        require(sym["symbol"] == binding["key"] and sym["tag"] == binding["tag"],
                f"SYMBOL_IDENTITY_MISMATCH: {name}")
        require(pid[1] < len(sym["pins"]), f"PIN_INDEX: {name}")
        label = sym["pins"][pid[1]]["pin"]
        require(isinstance(label, str) and label and ":" not in label and label == binding["designation"],
                f"PIN_DESIGNATION_MISMATCH: {name}")
        require(sum(p["pin"] == label for p in sym["pins"]) == 1, f"AMBIGUOUS_PIN: {name}")
        require(pid not in occupied, f"ALIASED_ENDPOINT: {name}")
        occupied.add(pid)
        mapped[name] = pid
        refs[name] = (page, f"#{pid[0]}:{label}")
        if ir.nodes[name].kind == "pin":
            owner = name.rsplit(".", 1)[0]
            require(bool(sym["tag"]), f"MISSING_DEVICE_TAG: {name}")
            owners[owner].add(sym["tag"])
            native_tags[sym["tag"]].add(owner)
    require(all(len(tags) == 1 for tags in owners.values()), "SPLIT_DEVICE_IDENTITY")
    require(all(len(devices) == 1 for devices in native_tags.values()), "MERGED_DEVICE_IDENTITY")
    wires = [e for e in ir.edges if e.kind == Kind.WIRE]
    return pages, mapped, refs, wires


def observed_connections(snapshot, managed):
    counts = Counter()
    external = []
    for row in snapshot["connections"]:
        a, b = point(row["from"]), point(row["to"])
        if a in managed and b in managed:
            counts[pair(a, b)] += 1
        elif a in managed or b in managed:
            external.append(pair(a, b))
    return counts, sorted(external)


def native_net_groups(snapshot, managed):
    require(snapshot["bridge_terminals"] is False, "NETLIST_MODE: require unbridged native snapshot")
    nets = unique_index(snapshot["nets"]["pins"], point)
    require(managed <= nets.keys(), "MISSING_NATIVE_NET_ENDPOINT")
    groups = defaultdict(set)
    for p in managed:
        net = nets[p]["net"]
        require(integer(net), "INVALID_NATIVE_NET_ID")
        groups[net].add(p)
    observed = {frozenset(c) for c in groups.values()}
    outside = sorted(p for p, row in nets.items() if p not in managed and row["net"] in groups)
    return observed, outside


def preview(ir, snapshot):
    pages, mapped, refs, wires = prepare(ir, snapshot)
    actual, external = observed_connections(snapshot, set(mapped.values()))
    require(not actual and not external, "PREEXISTING_CONNECTION: preview requires unwired managed pins")
    groups, outside = native_net_groups(snapshot, set(mapped.values()))
    require(not outside and all(len(g) == 1 for g in groups), "PREEXISTING_NET: preview requires isolated managed pins")
    seen = set()
    commands = []
    for edge in sorted(wires, key=lambda e: e.id):
        a, b = mapped[edge.a], mapped[edge.b]
        key = pair(a, b)
        require(key not in seen, f"PARALLEL_WIRE_UNSUPPORTED: {edge.id}")
        seen.add(key)
        page, start = refs[edge.a]
        target_page, end = refs[edge.b]
        require(page == target_page, f"CROSS_PAGE_ROUTE_UNSUPPORTED: {edge.id}")
        require(pages[page]["locked"] is False, f"LOCKED_PAGE: {page}")
        require(a[0] != b[0], f"SAME_SYMBOL_ROUTE_UNSUPPORTED: {edge.id}")
        commands.append({"wire": edge.id, "tool": "route", "arguments": {
            "page": page, "from": start, "to": end, "junction_policy": "explicit"},
            "edl_attributes": edge.attrs})
    return {"status": "PREVIEW_ONLY", "upstream": UPSTREAM, "commands": commands,
            "execute_automatically": False, "untranslated": ["device attributes", "wire attributes",
            "sources", "internal device behavior", "unused metadata", "cases"],
            "required_readback": ["list_connections", "list_nets(bridge_terminals=false)"]}


def verify(ir, snapshot):
    _, mapped, _, wires = prepare(ir, snapshot)
    managed = set(mapped.values())
    expected = Counter(pair(mapped[e.a], mapped[e.b]) for e in wires)
    actual, external = observed_connections(snapshot, managed)
    # Compare partitions of declared endpoints, not generated net IDs or labels.
    graph = nx.Graph()
    graph.add_nodes_from(managed)
    graph.add_edges_from(expected)
    wanted = {frozenset(c) for c in nx.connected_components(graph)}
    observed, outside = native_net_groups(snapshot, managed)
    def counts(c):
        return [{"endpoints": k, "count": v} for k, v in sorted(c.items())]
    missing, extra = expected - actual, actual - expected
    partitions_match = wanted == observed
    match = not (missing or extra or external or outside) and partitions_match
    return {"status": "MATCH_DECLARED_WIRES" if match else "MISMATCH", "upstream": UPSTREAM,
            "missing": counts(missing), "extra": counts(extra), "external_connections": external,
            "external_net_members": outside, "partitions_match": partitions_match,
            "scope": "physical wires and unbridged net membership only; not electrical safety or simulation"}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("preview", "verify"))
    p.add_argument("file", type=Path)
    p.add_argument("--library", type=Path, action="append", default=[])
    p.add_argument("--snapshot", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        def load(path):
            return parse(path.read_text(encoding="utf-8"), str(path))
        ir = compile_documents(load(args.file), *(load(f) for f in args.library))
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        result = {"preview": preview, "verify": verify}[args.command](ir, snapshot)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return int(result["status"] == "MISMATCH")
    except (EDLError, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
