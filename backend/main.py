"""Policy comparison pipeline.

    uv run python main.py [--strict]

Hyperparameters live in hyperparams.py. This file wires the graph.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # hyperparams.py is in the project root

from langgraph.graph import END, START, StateGraph

import hyperparams
from pipeline.app import cli
from pipeline.cached import step
from pipeline.evaluate import evaluate_pair, score_run
from pipeline.graph import PairOutput, PairState, RunState, compile_graph, fan_out, list_pairs
from pipeline.handoff import handoff
from pipeline.nodes.check import check_comparison
from pipeline.nodes.compare import compare_policies
from pipeline.nodes.parse import parse_pair


def pair_graph(cfg, evaluate=False):
    """One pair (old and new policy): parse -> compare -> check -> handoff [-> evaluate].
    A step reads the output of the step before it; its name is its hyperparameter section."""
    g = StateGraph(PairState, output_schema=PairOutput)
    g.add_node(step("parse", parse_pair, cfg.parse))  # both PDFs to text (no LLM)
    g.add_node(step("compare", compare_policies, cfg.compare))  # who, periods, premiums, every change
    g.add_node(step("check", check_comparison, cfg.check))  # every amount printed where it is said to be (no LLM)
    g.add_node("handoff", handoff)  # to the run service
    g.add_edge(START, "parse")
    g.add_edge("parse", "compare")
    g.add_edge("compare", "check")
    g.add_edge("check", "handoff")
    if evaluate:  # development only: compare with answer.json in the pair's folder
        g.add_node("evaluate", evaluate_pair)
        g.add_edge("handoff", "evaluate")
        g.add_edge("evaluate", END)
    else:
        g.add_edge("handoff", END)
    return compile_graph(g, cfg)


def build_graph(cfg, evaluate=False):
    """The whole run: find the pairs, then one parallel branch per pair [-> score].
    evaluate=True for development runs (CLI); the Docker server never sets it."""
    g = StateGraph(RunState)
    g.add_node("discover", list_pairs)
    g.add_node("process_pair", pair_graph(cfg, evaluate))
    g.add_edge(START, "discover")
    g.add_conditional_edges("discover", fan_out, ["process_pair"])
    if evaluate:  # development only: accuracy per key over the whole run
        g.add_node("score", score_run)
        g.add_edge("process_pair", "score")
        g.add_edge("score", END)
    else:
        g.add_edge("process_pair", END)
    return g.compile()


def main(argv=None):
    return cli(build_graph, hyperparams, argv)


if __name__ == "__main__":
    raise SystemExit(main())
