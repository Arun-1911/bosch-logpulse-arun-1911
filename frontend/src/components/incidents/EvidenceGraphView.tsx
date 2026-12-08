import cytoscape from "cytoscape";
import { useEffect, useMemo, useRef, useState } from "react";
import type { EvidenceGraph, GraphNodeKind } from "../../api/types";

/** Categorical slots in fixed order (validated: CVD-safe; labels always shown, so low contrast is relieved). */
export const NODE_STYLE: Record<
  GraphNodeKind,
  { color: string; shape: string; name: string }
> = {
  incident: { color: "#334155", shape: "round-rectangle", name: "Incident" },
  anomaly: { color: "#257de0", shape: "ellipse", name: "Anomaly" },
  session: { color: "#f47230", shape: "diamond", name: "VM instance" },
  request: { color: "#00b894", shape: "round-triangle", name: "Request" },
  template: { color: "#f2a600", shape: "round-tag", name: "Template" },
  event: { color: "#ee7fac", shape: "round-rectangle", name: "Log line" },
  location: { color: "#008a17", shape: "hexagon", name: "Location" },
};

const RELATION: Record<string, string> = {
  contains: "contains",
  about: "about",
  evidenced_by: "evidenced by",
  involves: "involves",
  located_on: "located on",
  uses_request: "uses request",
  logged_by: "logged by",
  correlated_with: "correlated with",
};

export const fmtBasis = (b: string[]) =>
  b.map((x) => x.replaceAll("_", " ")).join(" + ");

export function EvidenceGraphView({ graph }: { graph: EvidenceGraph }) {
  const ref = useRef<HTMLDivElement>(null);
  const [asTable, setAsTable] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const byId = useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const kinds = useMemo(
    () => [...new Set(graph.nodes.map((n) => n.kind))],
    [graph],
  );

  useEffect(() => {
    if (asTable || !ref.current) return;
    const root = graph.nodes.find((n) => n.kind === "incident")?.id;
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...graph.nodes.map((n) => ({
          data: {
            id: n.id,
            label: n.label.length > 34 ? `${n.label.slice(0, 33)}…` : n.label,
            kind: n.kind,
          },
        })),
        ...graph.edges.map((e, i) => ({
          data: {
            id: `e${i}`,
            index: i,
            source: e.source,
            target: e.target,
            relation: e.relation,
          },
        })),
      ],
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "font-size": 9,
            color: "#334155",
            "text-valign": "bottom",
            "text-margin-y": 3,
            "text-wrap": "wrap",
            "text-max-width": "110px",
            width: 18,
            height: 18,
            "border-width": 2,
            "border-color": "#ffffff",
          },
        },
        ...Object.entries(NODE_STYLE).map(([kind, s]) => ({
          selector: `node[kind = "${kind}"]`,
          style: {
            "background-color": s.color,
            shape: s.shape as cytoscape.Css.NodeShape,
          },
        })),
        {
          selector: 'node[kind = "incident"]',
          style: { width: 28, height: 28, "font-weight": "bold" },
        },
        {
          selector: "node:selected",
          style: { "border-color": "#0f172a", "border-width": 3 },
        },
        {
          selector: "edge:selected",
          style: { "line-color": "#0f172a", width: 3 },
        },
        {
          selector: "edge",
          style: {
            width: 1,
            "line-color": "#cbd5e1",
            "target-arrow-color": "#cbd5e1",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.7,
            "curve-style": "bezier",
          },
        },
        {
          selector: 'edge[relation = "correlated_with"]',
          style: {
            width: 2,
            "line-color": "#64748b",
            "line-style": "dashed",
            "target-arrow-shape": "none",
          },
        },
      ],
      layout: root
        ? {
            name: "breadthfirst",
            directed: true,
            roots: [root],
            spacingFactor: 1.1,
            padding: 16,
          }
        : { name: "cose", padding: 16 },
      wheelSensitivity: 0.3,
    });
    cy.on("tap", "node", (evt) => setSelected(evt.target.id()));
    cy.on("tap", "edge", (evt) =>
      setSelected(`edge:${evt.target.data("index")}`),
    );
    cy.on("tap", (evt) => {
      if (evt.target === cy) setSelected(null);
    });
    return () => cy.destroy();
  }, [graph, asTable]);

  const sel = selected ? byId.get(selected) : undefined;
  const selEdge = selected?.startsWith("edge:")
    ? graph.edges[Number(selected.slice(5))]
    : undefined;
  return (
    <div className="space-y-2" data-testid="evidence-graph">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ul
          className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-neutral-600"
          aria-label="Legend"
        >
          {kinds.map((k) => (
            <li key={k} className="flex items-center gap-1">
              <span
                className="inline-block size-2.5 rounded-sm"
                style={{ backgroundColor: NODE_STYLE[k].color }}
              />
              {NODE_STYLE[k].name}
            </li>
          ))}
          <li className="flex items-center gap-1">
            <span className="inline-block w-4 border-t-2 border-dashed border-neutral-500" />{" "}
            correlated with
          </li>
        </ul>
        <button
          type="button"
          onClick={() => setAsTable(!asTable)}
          className="text-xs font-medium text-ink hover:text-brand-700"
        >
          {asTable ? "Show graph" : "Show as table"}
        </button>
      </div>
      <p className="text-[11px] text-amber-800">
        {graph.caveat}
        {graph.truncated &&
          " Some evidence was left out to keep the graph readable."}
      </p>
      {/* Distinct keys: React must not reuse Cytoscape's container for the table, or cy.destroy()
          empties the table it now holds. */}
      {asTable ? (
        <div key="table" className="max-h-96 overflow-auto">
          <table className="w-full text-left text-xs" data-testid="graph-table">
            <thead className="text-neutral-500">
              <tr>
                <th className="py-1 pr-2 font-medium">From</th>
                <th className="py-1 pr-2 font-medium">Relation</th>
                <th className="py-1 font-medium">To</th>
              </tr>
            </thead>
            <tbody>
              {graph.edges.map((e, i) => (
                <tr key={i} className="border-t border-neutral-100 align-top">
                  <td className="py-1 pr-2">
                    <span className="text-neutral-400">
                      {NODE_STYLE[byId.get(e.source)?.kind ?? "event"].name}
                    </span>{" "}
                    {byId.get(e.source)?.label}
                  </td>
                  <td className="py-1 pr-2 whitespace-nowrap">
                    {RELATION[e.relation] ?? e.relation}
                    {e.basis.length > 0 && (
                      <span className="block text-neutral-500">
                        {fmtBasis(e.basis)}
                      </span>
                    )}
                  </td>
                  <td className="py-1">
                    <span className="text-neutral-400">
                      {NODE_STYLE[byId.get(e.target)?.kind ?? "event"].name}
                    </span>{" "}
                    {byId.get(e.target)?.label}
                    {e.note && (
                      <span className="block text-[11px] text-neutral-400">
                        {e.note}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div
          key="graph"
          ref={ref}
          className="h-[28rem] w-full rounded border border-neutral-200 bg-neutral-50/50"
          role="img"
          aria-label="Evidence graph; use the table view for a text version"
        />
      )}
      {!asTable && (
        <p className="text-[11px] text-neutral-400">
          Click a node or edge for details; scroll to zoom, drag to pan.
        </p>
      )}
      {selEdge && !asTable && (
        <div
          className="rounded border border-line bg-white p-2 text-xs"
          data-testid="graph-selection"
        >
          {byId.get(selEdge.source)?.label}{" "}
          <span className="font-medium text-neutral-800">
            {RELATION[selEdge.relation] ?? selEdge.relation}
          </span>{" "}
          {byId.get(selEdge.target)?.label}
          {selEdge.basis.length > 0 && (
            <p className="mt-0.5 text-neutral-700">
              Basis: {fmtBasis(selEdge.basis)}
            </p>
          )}
          {selEdge.note && (
            <p className="mt-0.5 break-all text-neutral-500">{selEdge.note}</p>
          )}
        </div>
      )}
      {sel && !asTable && (
        <div
          className="rounded border border-line bg-white p-2 text-xs"
          data-testid="graph-selection"
        >
          <span className="text-neutral-400">{NODE_STYLE[sel.kind].name}</span>{" "}
          <span className="font-medium text-neutral-800">{sel.label}</span>
          {sel.detail && (
            <p className="mt-0.5 break-all text-neutral-600">{sel.detail}</p>
          )}
        </div>
      )}
    </div>
  );
}
