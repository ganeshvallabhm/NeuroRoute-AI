import { useEffect, useMemo, useState, type ReactElement } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
} from "@xyflow/react";
import type { WorkflowGraphDTO, WorkflowNodeDTO } from "../lib/api";

type RouteNode = Node<Record<string, unknown>, "workflowNode">;

function nodeColor(status: string): string {
  if (status === "completed") return "#42d6a4";
  if (status === "failed" || status === "cancelled") return "#f26d75";
  if (status === "running") return "#7dd3fc";
  if (status === "superseded" || status === "skipped") return "#a8a4b8";
  return "#a78bfa";
}

function WorkflowCanvasInner({
  graph,
  compact = false,
  onSelectNode,
}: {
  graph: WorkflowGraphDTO | null;
  compact?: boolean;
  onSelectNode?: (node: WorkflowNodeDTO) => void;
}) {
  const nodes = useMemo<RouteNode[]>(() => {
    if (!graph) return [];
    const stages = new Map<string, number>();
    return graph.nodes.map((node) => {
      const depth = node.dependencies.length === 0
        ? 0
        : Math.min(
            4,
            1 + node.dependencies.reduce((best, dep) => {
              const depIndex = graph.nodes.findIndex((candidate) => candidate.node_id === dep);
              return Math.max(best, depIndex >= 0 ? stages.get(dep) ?? 0 : 0);
            }, 0),
          );
      const lane = [...stages.values()].filter((value) => value === depth).length;
      stages.set(node.node_id, depth);
      return {
        id: node.node_id,
        type: "workflowNode",
        position: { x: 40 + depth * 220, y: 60 + lane * 150 },
        data: node as unknown as Record<string, unknown>,
        style: {
          width: 180,
          border: `1px solid ${nodeColor(node.status)}`,
          borderRadius: 10,
          background: "#171923",
          color: "#f8fafc",
          padding: 10,
        },
      };
    });
  }, [graph]);

  const edges = useMemo<Edge[]>(() => {
    if (!graph) return [];
    return graph.edges.map((edge, index) => ({
      id: `${edge.source}-${edge.target}-${index}`,
      source: edge.source,
      target: edge.target,
      label: edge.binding ?? undefined,
      type: "smoothstep",
      animated: edge.target.startsWith("verify") || edge.target.startsWith("synth_esc"),
      style: { stroke: "#8b5cf6" },
    }));
  }, [graph]);

  const [renderError, setRenderError] = useState<string | null>(null);

  useEffect(() => setRenderError(null), [graph]);

  if (!graph) {
    return <div className="empty-state"><h3>No workflow available</h3><p>Run an inference request to create a real DAG.</p></div>;
  }

  return (
    <div className={`workflow-canvas${compact ? " workflow-canvas--compact" : ""}`}>
      {renderError ? (
        <div className="empty-state" role="alert"><h3>Workflow unavailable</h3><p>{renderError}</p></div>
      ) : (
        <ReactFlow
          nodes={nodes}
          edges={edges}
          fitView
          fitViewOptions={{ padding: 0.18, minZoom: 0.35, maxZoom: 1.2 }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable
          onNodeClick={(_event, node) => onSelectNode?.(node.data as unknown as WorkflowNodeDTO)}
          minZoom={0.25}
          maxZoom={1.6}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={18} size={1} />
          <Controls showInteractive={false} />
          {!compact ? <MiniMap pannable zoomable /> : null}
        </ReactFlow>
      )}
    </div>
  );
}

export function WorkflowCanvas(props: {
  graph: WorkflowGraphDTO | null;
  compact?: boolean;
  onSelectNode?: (node: WorkflowNodeDTO) => void;
}): ReactElement {
  return (
    <ReactFlowProvider>
      <WorkflowCanvasInner {...props} />
    </ReactFlowProvider>
  );
}
