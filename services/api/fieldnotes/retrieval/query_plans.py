"""Metadata-only plans for the capacity probe's fixed synthetic keyword query."""

from typing import Any

from sqlalchemy import Connection, event

from fieldnotes.domain.search import candidates


def summarize(plan: dict[str, Any]) -> dict[str, Any]:
    nodes = []

    def visit(node: dict[str, Any]) -> None:
        # Never copy expressions, query text, parameters, output or filter values.
        nodes.append(
            {
                "node": node["Node Type"],
                "relation": node.get("Relation Name"),
                "rows": node.get("Actual Rows", 0),
                "loops": node.get("Actual Loops", 0),
                "total_ms": node.get("Actual Total Time", 0),
                "shared_hits": node.get("Shared Hit Blocks", 0),
                "shared_reads": node.get("Shared Read Blocks", 0),
            }
        )
        for child in node.get("Plans", []):
            visit(child)

    visit(plan["Plan"])
    return {
        "planning_ms": plan["Planning Time"],
        "execution_ms": plan["Execution Time"],
        "nodes": nodes,
    }


def keyword_plans(conn: Connection, workspace: str) -> dict[str, Any]:
    return {kind: _keyword_plan(conn, workspace, kind) for kind in ["source", "note"]}


def _keyword_plan(conn: Connection, workspace: str, kind: str) -> dict[str, Any]:
    captured: list[tuple[str, Any]] = []

    def capture(
        connection: Connection,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        captured.append((statement, parameters))

    event.listen(conn, "before_cursor_execute", capture)
    try:
        candidates(
            conn,
            workspace,
            "durable publication",
            {
                "types": ["source", "note"],
                "source_ids": [],
                "collection_ids": [],
                "tag_ids": [],
            },
            kind,
        )
    finally:
        event.remove(conn, "before_cursor_execute", capture)
    statement, parameters = captured[-1]
    plan = conn.exec_driver_sql(
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement,
        parameters,
    ).scalar_one()
    return summarize(plan[0])
