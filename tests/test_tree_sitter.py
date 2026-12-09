"""Tree-sitter code parser (non-Python languages) and multi-language code graph."""
from pathlib import Path

from backend.app.indexing.code_graph import build_edges
from backend.app.ingestion.detect import classify
from backend.app.ingestion.parsers import parse_file
from backend.app.ingestion.parsers import tree_sitter_code as tsc

TS = '''import { Router } from "express";
import { hashPassword } from "./crypto";

/** Handles user accounts. */
export class UserService extends BaseService {
  // Finds a user by id
  async getById(id: string) {
    return normalize(await this.repo.find(id));
  }
}

export const createUser = async (name: string) => hashPassword(name);

const router = Router();
router.get("/users/:id", async (req, res) => {
  res.json(await svc.getById(req.params.id));
});
'''

JAVA = '''package com.acme;
import java.util.List;
/** Invoice service. */
public class InvoiceService extends BaseInvoice implements Payable {
    public double total() { return tax(1) + 2; }
}
'''

GO = '''package main
import (
\t"fmt"
\t"net/http"
)
// Server holds config.
type Server struct { Addr string }
// Start runs it.
func (s *Server) Start() error { fmt.Println(s.Addr); return http.ListenAndServe(s.Addr, nil) }
'''


def _parse(tmp_path: Path, name: str, src: str):
    f = tmp_path / name
    f.write_text(src, encoding="utf-8")
    return tsc.parse(f, name)


def _by_symbol(chunks):
    return {c.symbol: c for c in chunks if c.symbol}


def test_typescript_classes_methods_arrow_functions_and_gaps(tmp_path):
    chunks = _parse(tmp_path, "svc.ts", TS)
    s = _by_symbol(chunks)
    cls, m, fn = s["UserService"], s["UserService.getById"], s["createUser"]
    assert cls.symbol_type == "class" and cls.extra["bases"] == ["BaseService"]
    assert "Handles user accounts" in cls.extra["docstring"]
    assert m.symbol_type == "method" and (m.start_line, m.end_line) == (6, 9)
    assert {"normalize", "find"} <= set(m.extra["calls"]) and "Finds a user" in m.extra["docstring"]
    assert fn.symbol_type == "function" and fn.extra["calls"] == ["hashPassword"]
    module = s["svc.ts"]
    assert module.symbol_type == "module" and module.extra["imports"] == ["./crypto", "express"]
    windows = [c for c in chunks if c.symbol_type == "window"]
    assert any("router.get" in c.text for c in windows)          # top-level route code is not lost
    assert all(c.language == "typescript" for c in chunks)


def test_java_and_go(tmp_path):
    j = _by_symbol(_parse(tmp_path, "InvoiceService.java", JAVA))
    assert j["InvoiceService"].extra["bases"] == ["BaseInvoice", "Payable"]
    assert j["InvoiceService"].extra["docstring"] == "Invoice service."
    assert j["InvoiceService.total"].symbol_type == "method" and "tax" in j["InvoiceService.total"].extra["calls"]
    g = _by_symbol(_parse(tmp_path, "main.go", GO))
    assert g["Server"].symbol_type == "class" and g["Server"].extra["docstring"] == "Server holds config."
    start = g["Server.Start"]
    assert start.symbol_type == "method" and {"Println", "ListenAndServe"} <= set(start.extra["calls"])
    assert g["main.go"].extra["imports"] == ["fmt", "net/http"]


def test_many_languages_find_definitions(tmp_path):
    samples = {
        "lib.rs": ("pub struct Cache {}\nimpl Cache { pub fn get(&self) -> u8 { 1 } }\n", "Cache.get"),
        "util.c": ('#include "util.h"\nint add(int a, int b) { return a + b; }\n', "add"),
        "svc.cs": ("class OrderController { public int Get(int id) { return Find(id); } }\n", "OrderController.Get"),
        "app.rb": ("class Cart < Base\n  def add(item)\n    items.push(item)\n  end\nend\n", "Cart.add"),
        "a.php": ("<?php\nclass U { public function show($id) { return find($id); } }\n", "U.show"),
        "m.kt": ("class Repo { fun load(id: Int): Int = query(id) }\n", "Repo.load"),
        "s.swift": ("class Greeter { func greet() -> String { return fmt() } }\n", "Greeter.greet"),
        "run.sh": ("#!/bin/bash\ndeploy() {\n  docker build .\n}\n", "deploy"),
        "x.scala": ("object Main { def run(): Unit = println(1) }\n", "Main.run"),
    }
    for name, (src, symbol) in samples.items():
        s = _by_symbol(_parse(tmp_path, name, src))
        assert symbol in s, f"{name}: {sorted(s)}"


def test_unknown_or_template_languages_fall_back_to_windows(tmp_path):
    f = tmp_path / "page.html"
    f.write_text("<html>\n<body>hi</body>\n</html>\n", encoding="utf-8")
    chunks = tsc.parse(f, "page.html", "html")
    assert chunks and all(c.symbol_type == "window" for c in chunks)


def test_broken_code_still_indexes(tmp_path):
    chunks = _parse(tmp_path, "bad.ts", "export function ok() { return 1 }\nclass {{{ broken\n")
    assert "ok" in _by_symbol(chunks)


def _repo_chunks(root: Path, files: dict[str, str]):
    chunks = []
    for rel, src in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(src, encoding="utf-8")
    for rel in files:
        kind, _ = classify(root / rel, rel, 5)
        chunks += parse_file(root / rel, rel, kind)[0]
    return chunks


def test_multi_language_graph_edges(tmp_path):
    chunks = _repo_chunks(tmp_path, {
        "web/services/user.ts": "export class Base {}\nexport class UserService extends Base { get() { return load(); } }\n"
                                "export function load() { return 1; }\n",
        "web/routes/users.ts": 'import { UserService } from "../services/user";\n'
                               "export function handle() { return new UserService().get(); }\n",
        "api/com/acme/Invoice.java": "package com.acme;\npublic class Invoice { double total() { return Tax.rate(); } }\n",
        "api/com/acme/Tax.java": "package com.acme;\npublic class Tax { static double rate() { return 0.2; } }\n",
        "native/util.h": "int add(int a, int b);\n",
        "native/util.c": '#include "util.h"\nint add(int a, int b) { return a + b; }\n',
        "native/main.c": '#include "util.h"\nint main(void) { return add(1, 2); }\n',
    })
    edges = {(e["src"], e["dst"], e["kind"]) for e in build_edges(chunks)}
    assert ("file:web/routes/users.ts", "file:web/services/user.ts", "imports") in edges
    assert ("sym:web/routes/users.ts::handle", "sym:web/services/user.ts::UserService.get", "calls") in edges
    assert ("sym:web/services/user.ts::UserService", "sym:web/services/user.ts::Base", "inherits") in edges
    assert ("sym:api/com/acme/Invoice.java::Invoice.total", "sym:api/com/acme/Tax.java::Tax.rate", "calls") in edges
    assert ("sym:native/main.c::main", "sym:native/util.c::add", "calls") in edges
