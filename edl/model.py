from dataclasses import dataclass, field, asdict
from enum import Enum
from .parser import Loc


class Role(str, Enum):
    L = 'L'
    N = 'N'
    PE = 'PE'
    DC_POS = 'DC_POS'
    DC_NEG = 'DC_NEG'
    ANY = 'ANY'


class Kind(str, Enum):
    WIRE = 'wire'
    BRIDGE = 'bridge'
    BOND = 'bond'
    INTERNAL = 'internal'
    CANDIDATE = 'candidate'


@dataclass(frozen=True)
class PinDef:
    role: Role
    bridgeable: bool = False


@dataclass(frozen=True)
class LinkDef:
    a: str
    b: str
    guard: tuple[str, bool] | None = None


@dataclass
class TypeDef:
    name: str
    pins: dict[str, PinDef] = field(default_factory=dict)
    states: set[str] = field(default_factory=set)
    links: list[LinkDef] = field(default_factory=list)


@dataclass(frozen=True)
class Node:
    id: str
    role: Role
    kind: str
    bridgeable: bool = False
    attrs: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Edge:
    id: str
    kind: Kind
    a: str
    b: str
    guard: tuple[str, bool] | None = None
    attrs: dict = field(default_factory=dict)
    loc: Loc | None = None


@dataclass(frozen=True)
class Device:
    id: str
    type: str
    attrs: dict


@dataclass(frozen=True)
class Mock:
    id: str
    reason: str
    endpoints: tuple[str, ...]
    loc: Loc


@dataclass(frozen=True)
class Expectation:
    connected: bool
    a: str
    b: str


@dataclass
class Case:
    id: str
    states: dict[str, bool | None] = field(default_factory=dict)
    expectations: list[Expectation] = field(default_factory=list)


@dataclass
class IR:
    types: dict[str, TypeDef] = field(default_factory=dict)
    devices: dict[str, Device] = field(default_factory=dict)
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    states: set[str] = field(default_factory=set)
    cables: dict[str, dict[str, str]] = field(default_factory=dict)
    unused: set[str] = field(default_factory=set)
    mocks: list[Mock] = field(default_factory=list)
    cases: dict[str, Case] = field(default_factory=dict)
    gaps: list[dict] = field(default_factory=list)

    @property
    def complete(self):
        return not self.mocks and not self.gaps

    def to_dict(self):
        return {
            'schema': 'edl.ir/0.1', 'declared_scope_complete': self.complete,
            'types': {k: {**asdict(v), 'states': sorted(v.states)} for k,v in sorted(self.types.items())},
            'devices': [asdict(v) for _,v in sorted(self.devices.items())],
            'nodes': [asdict(v) for _,v in sorted(self.nodes.items())],
            'edges': [asdict(e) for e in sorted(self.edges, key=lambda e:e.id)],
            'sources': dict(sorted(self.sources.items())),
            'states': sorted(self.states),
            'cables': dict(sorted(self.cables.items())),
            'unused': sorted(self.unused),
            'mocks': [asdict(m) for m in self.mocks],
            'gaps': self.gaps,
            'cases': [asdict(c) for _,c in sorted(self.cases.items())]
        }
