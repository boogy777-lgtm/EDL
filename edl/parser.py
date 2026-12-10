from dataclasses import dataclass
from pathlib import Path
import json
from lark import Lark, Transformer, v_args
from lark.exceptions import UnexpectedInput


@dataclass(frozen=True)
class Loc:
    file: str
    line: int
    column: int

    def __str__(self):
        return f'{self.file}:{self.line}:{self.column}'


@dataclass(frozen=True)
class Statement:
    kind: str
    values: tuple
    loc: Loc


@dataclass(frozen=True)
class Document:
    version: str
    statements: tuple[Statement, ...]


class EDLError(Exception):
    pass


PARSER = Lark.open(str(Path(__file__).with_name('grammar.lark')), parser='lalr',
                   propagate_positions=True, maybe_placeholders=False)


class ToAST(Transformer):
    def __init__(self, filename):
        super().__init__()
        self.filename = filename

    ID = staticmethod(str)
    ESCAPED_STRING = staticmethod(lambda token: json.loads(str(token)))

    def __default__(self, data, children, meta):
        return Statement(str(data), tuple(children), Loc(self.filename, meta.line, meta.column))

    def start(self, children):
        return Document(children[0], tuple(children[1:]))

    def names(self, children): return tuple(children)
    def endpoint(self, children): return '.'.join(children)
    def path(self, children): return tuple(children)
    def attrs(self, children): return tuple(children)
    def attr(self, children): return tuple(children)
    def string(self, children): return children[0]
    def zero(self, _): return False
    def one(self, _): return True
    def unknown(self, _): return None
    def bridgeable(self, _): return True
    def connected(self, _): return True
    def disconnected(self, _): return False
    def positive_guard(self, children): return (children[0], True)
    def negative_guard(self, children): return (children[0], False)


def parse(text: str, filename='<input>') -> Document:
    try:
        doc = ToAST(filename).transform(PARSER.parse(text))
    except UnexpectedInput as exc:
        raise EDLError(f'{filename}:{exc.line}:{exc.column}: SYNTAX: {exc.get_context(text).strip()}') from exc
    except Exception as exc:
        # Lark wraps invalid JSON escapes in VisitError.
        raise EDLError(f'{filename}: invalid literal: {exc}') from exc
    if doc.version != '0.1':
        raise EDLError(f'{filename}: unsupported EDL version {doc.version!r}')
    return doc
