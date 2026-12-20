"""Bounded experimental HTML arena. This is not an HTML5 tree builder."""

from html import escape
from html.parser import HTMLParser

VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    ]
)


class Arena(HTMLParser):
    def __init__(self, max_nodes=100_000, max_depth=128):
        super().__init__(convert_charrefs=True)
        self.nodes = [
            {
                "tag": "#document",
                "attrs": {},
                "text": "",
                "children": [],
                "parent": None,
            }
        ]
        self.stack = [0]
        self.max_nodes, self.max_depth = max_nodes, max_depth

    @classmethod
    def parse(cls, source, **limits):
        arena = cls(**limits)
        arena.feed(source)
        arena.close()
        arena._insert_implicit_head()
        return arena

    def _insert_implicit_head(self):
        html = next(
            (index for index, node in enumerate(self.nodes) if node["tag"] == "html"),
            None,
        )
        if html is None or any(node["tag"] == "head" for node in self.nodes):
            return
        body = next(
            (
                child
                for child in self.nodes[html]["children"]
                if self.nodes[child]["tag"] == "body"
            ),
            None,
        )
        if body is None:
            return
        if len(self.nodes) >= self.max_nodes:
            raise ValueError("HTML node limit exceeded")
        head = len(self.nodes)
        self.nodes.append(
            {"tag": "head", "attrs": {}, "text": "", "children": [], "parent": html}
        )
        children = self.nodes[html]["children"]
        children.insert(children.index(body), head)

    def add(self, tag, attrs=None, text=""):
        if len(self.nodes) >= self.max_nodes:
            raise ValueError("HTML node limit exceeded")
        if len(self.stack) > self.max_depth:
            raise ValueError("HTML depth limit exceeded")
        identity = len(self.nodes)
        parent = self.stack[-1]
        self.nodes.append(
            {
                "tag": tag,
                "attrs": attrs or {},
                "text": text,
                "children": [],
                "parent": parent,
            }
        )
        self.nodes[parent]["children"].append(identity)
        return identity

    def handle_starttag(self, tag, attrs):
        identity = self.add(tag, dict(attrs))
        if tag not in VOID:
            self.stack.append(identity)

    def handle_startendtag(self, tag, attrs):
        self.add(tag, dict(attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.nodes[self.stack[index]]["tag"] == tag:
                del self.stack[index:]
                return

    def handle_data(self, text):
        if text:
            self.add("#text", text=text)

    def handle_comment(self, text):
        self.add("#comment", text=text)

    def serialize(self, identity=0):
        node = self.nodes[identity]
        tag = node["tag"]
        if tag == "#text":
            parent = self.nodes[node["parent"]] if node["parent"] is not None else None
            return (
                node["text"]
                if parent and parent["tag"] in {"script", "style"}
                else escape(node["text"], quote=False)
            )
        if tag == "#comment":
            return "<!--" + node["text"].replace("--", "") + "-->"
        inside = "".join(self.serialize(child) for child in node["children"])
        if tag == "#document":
            return inside
        attrs = "".join(
            " "
            + key
            + ('="' + escape(value, quote=True) + '"' if value is not None else "")
            for key, value in node["attrs"].items()
        )
        opening = "<" + tag + attrs + ">"
        return opening if tag in VOID else opening + inside + "</" + tag + ">"
