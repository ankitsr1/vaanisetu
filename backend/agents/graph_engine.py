"""Visual node-edge conversation state machine & validator for VaaniSetu Voice Agents."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

VALID_NODE_KINDS = frozenset({"prompt", "condition", "tool", "disclosure", "transfer", "end"})
VALID_TRANSITION_MODES = frozenset({"always", "keyword", "intent", "max_turns"})


@dataclass
class GraphTransition:
    target_node_id: str
    condition: str = "always"
    keywords: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> GraphTransition:
        return cls(
            target_node_id=str(raw.get("target_node_id", "")).strip(),
            condition=str(raw.get("condition", "always")).strip().lower(),
            keywords=[
                str(k).strip().lower() for k in (raw.get("keywords") or []) if str(k).strip()
            ],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_node_id": self.target_node_id,
            "condition": self.condition,
            "keywords": list(self.keywords),
        }


@dataclass
class GraphNode:
    node_id: str
    kind: str = "prompt"
    label: str = ""
    prompt_template: str = ""
    transitions: list[GraphTransition] = field(default_factory=list)
    tool_name: str | None = None
    required_phrase: str | None = None
    disclosure_text: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> GraphNode:
        return cls(
            node_id=str(raw.get("node_id", "")).strip(),
            kind=str(raw.get("kind", "prompt")).strip().lower(),
            label=str(raw.get("label", "")).strip(),
            prompt_template=str(raw.get("prompt_template", "")).strip(),
            transitions=[GraphTransition.from_dict(t) for t in (raw.get("transitions") or [])],
            tool_name=(str(raw["tool_name"]).strip() if raw.get("tool_name") else None),
            required_phrase=(
                str(raw["required_phrase"]).strip() if raw.get("required_phrase") else None
            ),
            disclosure_text=(
                str(raw["disclosure_text"]).strip() if raw.get("disclosure_text") else None
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "kind": self.kind,
            "label": self.label,
            "prompt_template": self.prompt_template,
            "transitions": [t.to_dict() for t in self.transitions],
            "tool_name": self.tool_name,
            "required_phrase": self.required_phrase,
            "disclosure_text": self.disclosure_text,
        }


@dataclass
class AgentGraphDefinition:
    entry_node_id: str
    nodes: list[GraphNode]
    max_turns: int = 12

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AgentGraphDefinition:
        return cls(
            entry_node_id=str(raw.get("entry_node_id", "")).strip(),
            nodes=[GraphNode.from_dict(n) for n in (raw.get("nodes") or [])],
            max_turns=max(1, min(50, int(raw.get("max_turns", 12)))),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_node_id": self.entry_node_id,
            "nodes": [n.to_dict() for n in self.nodes],
            "max_turns": self.max_turns,
        }


def validate_agent_graph(raw_graph: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate node schema, edge targets, reachability, and termination paths."""
    graph = AgentGraphDefinition.from_dict(raw_graph)
    errors: list[str] = []
    if not graph.nodes:
        return False, ["Agent graph must contain at least one node."]

    node_map: dict[str, GraphNode] = {}
    for node in graph.nodes:
        if not node.node_id:
            errors.append("Every graph node must define a non-empty node_id.")
            continue
        if node.node_id in node_map:
            errors.append(f"Duplicate node_id detected: {node.node_id!r}.")
            continue
        if node.kind not in VALID_NODE_KINDS:
            errors.append(
                f"Node {node.node_id!r} has invalid kind {node.kind!r}; "
                f"expected one of {sorted(VALID_NODE_KINDS)}."
            )
        if node.kind == "tool" and not node.tool_name:
            errors.append(f"Tool node {node.node_id!r} must specify tool_name.")
        if node.kind == "disclosure" and not (node.disclosure_text or node.prompt_template):
            errors.append(f"Disclosure node {node.node_id!r} needs disclosure_text.")
        node_map[node.node_id] = node

    if graph.entry_node_id not in node_map:
        errors.append(f"entry_node_id {graph.entry_node_id!r} not found in nodes.")

    for node in node_map.values():
        for edge in node.transitions:
            if edge.condition not in VALID_TRANSITION_MODES:
                errors.append(
                    f"Node {node.node_id!r} has invalid transition condition {edge.condition!r}."
                )
            if edge.target_node_id not in node_map:
                errors.append(
                    f"Node {node.node_id!r} transitions to unknown target {edge.target_node_id!r}."
                )

    if graph.entry_node_id in node_map:
        visited: set[str] = set()
        queue: deque[str] = deque([graph.entry_node_id])
        while queue:
            cur = queue.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            for edge in node_map[cur].transitions:
                if edge.target_node_id in node_map and edge.target_node_id not in visited:
                    queue.append(edge.target_node_id)
        unreachable = sorted(set(node_map.keys()) - visited)
        if unreachable:
            errors.append(f"Unreachable graph nodes from entry: {', '.join(unreachable)}.")

    has_terminal = any(
        n.kind in {"end", "transfer"} or not n.transitions for n in node_map.values()
    )
    if not has_terminal:
        errors.append("Graph must include at least one terminal ('end'/'transfer') node.")

    return len(errors) == 0, errors


def _execute_builtin_tool(tool_name: str, user_text: str) -> dict[str, Any]:
    """Deterministic zero-network mock-safe domain tools for agent graph evaluation."""
    lower = user_text.lower()
    if tool_name == "lookup_opd_slot":
        dept = "Cardiology" if "cardio" in lower or "heart" in lower else "General Medicine"
        return {
            "tool": tool_name,
            "department": dept,
            "slot": "Tomorrow 10:30 AM",
            "token": "OPD-42",
        }
    if tool_name == "verify_pod_otp":
        return {"tool": tool_name, "verified": True, "awb_status": "Out for Delivery"}
    if tool_name == "lookup_emi_account":
        return {"tool": tool_name, "due_amount_inr": 4250, "due_date": "10th of month"}
    if tool_name == "check_pnr_status":
        return {"tool": tool_name, "pnr": "4128901234", "status": "CNF B4-28", "eta": "On Time"}
    return {"tool": tool_name, "status": "executed", "echo": user_text[:80]}


@dataclass
class GraphStepResult:
    node_id: str
    node_kind: str
    reply_text: str
    tool_result: dict[str, Any] | None
    next_node_id: str | None
    should_end: bool
    turn_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_kind": self.node_kind,
            "reply_text": self.reply_text,
            "tool_result": self.tool_result,
            "next_node_id": self.next_node_id,
            "should_end": self.should_end,
            "turn_count": self.turn_count,
        }


_TOOL_LABEL_MAP: dict[str, str] = {
    "due_amount_inr": "Due amount (INR)",
    "due_date": "Due date",
    "awb_status": "Delivery status",
    "verified": "OTP verified",
    "department": "Department",
    "slot": "Slot",
    "token": "Token",
    "pnr": "PNR",
    "status": "Status",
    "eta": "ETA",
}


def _format_tool_details(tool_result: dict[str, Any]) -> str:
    """Format builtin tool output into natural speech without snake_case keys."""
    parts: list[str] = []
    for k, v in tool_result.items():
        if k == "tool":
            continue
        label = _TOOL_LABEL_MAP.get(k, k.replace("_", " ").capitalize())
        val = "Yes" if v is True else ("No" if v is False else str(v))
        parts.append(f"{label}: {val}")
    return ", ".join(parts)


class AgentGraphRunner:
    """Stateful execution cursor over a validated AgentGraphDefinition."""

    def __init__(
        self,
        graph_dict: dict[str, Any],
        *,
        checkpoint_cb: Callable[[GraphStepResult], None] | None = None,
    ) -> None:
        ok, errs = validate_agent_graph(graph_dict)
        if not ok:
            raise ValueError("; ".join(errs))
        self.definition = AgentGraphDefinition.from_dict(graph_dict)
        self.nodes: dict[str, GraphNode] = {n.node_id: n for n in self.definition.nodes}
        self.current_node_id: str | None = self.definition.entry_node_id
        self.turn_count = 0
        self._checkpoint_cb = checkpoint_cb

    def step(self, user_text: str = "") -> GraphStepResult:
        if self.current_node_id is None or self.current_node_id not in self.nodes:
            return GraphStepResult(
                node_id="ended",
                node_kind="end",
                reply_text="Thank you for calling VaaniSetu. Goodbye.",
                tool_result=None,
                next_node_id=None,
                should_end=True,
                turn_count=self.turn_count,
            )

        self.turn_count += 1
        node = self.nodes[self.current_node_id]
        lower_user = user_text.lower()
        tool_result: dict[str, Any] | None = None
        if node.kind == "tool" and node.tool_name:
            tool_result = _execute_builtin_tool(node.tool_name, user_text)

        reply = node.disclosure_text or node.prompt_template or node.label or "How may I help you?"
        if node.required_phrase and node.required_phrase.lower() not in reply.lower():
            reply = f"{node.required_phrase} {reply}".strip()
        if tool_result:
            details = _format_tool_details(tool_result)
            reply = f"{reply} ({details})".strip()

        next_node: str | None = None
        for edge in node.transitions:
            if edge.condition == "always":
                next_node = edge.target_node_id
                break
            if edge.condition == "keyword" and any(k in lower_user for k in edge.keywords):
                next_node = edge.target_node_id
                break
            if edge.condition == "intent" and any(k in lower_user for k in edge.keywords):
                next_node = edge.target_node_id
                break
            if edge.condition == "max_turns" and self.turn_count >= self.definition.max_turns:
                next_node = edge.target_node_id
                break

        if next_node is None and node.transitions:
            fallback = [t for t in node.transitions if t.condition == "always"]
            next_node = (
                fallback[0].target_node_id if fallback else node.transitions[-1].target_node_id
            )

        should_end = (
            node.kind in {"end", "transfer"}
            or next_node is None
            or self.turn_count >= self.definition.max_turns
        )
        prev_id = node.node_id
        self.current_node_id = None if should_end else next_node
        result = GraphStepResult(
            node_id=prev_id,
            node_kind=node.kind,
            reply_text=reply,
            tool_result=tool_result,
            next_node_id=self.current_node_id,
            should_end=should_end,
            turn_count=self.turn_count,
        )
        if self._checkpoint_cb is not None:
            self._checkpoint_cb(result)
        return result
