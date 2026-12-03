import { useEffect, useMemo, useState, type ReactElement } from "react";
import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import { Boxes, Calculator, Eye, FileSearch, Gauge, ShieldCheck, Sparkles } from "lucide-react";
import type { WorkflowGraphDTO, WorkflowNodeDTO } from "../lib/api";

type RouteNode = Node<Record<string, unknown>, "workflowNode">;

function componentPresentation(componentId: string): { label: string; icon: typeof Boxes; tone: string } {
  if (componentId.includes("calculator")) return { label: "Deterministic calculator", icon: Calculator, tone: "cyan" };
  if (componentId.includes("retriever")) return { label: "TF-IDF retrieval", icon: FileSearch, tone: "violet" };
  if (componentId.includes("vision")) return { label: "Vision handler", icon: Eye, tone: "amber" };
  if (componentId.includes("verifier")) return { label: "Task verifier", icon: ShieldCheck, tone: "coral" };
  if (componentId.includes("lightweight")) return { label: "Lightweight model", icon: Sparkles, tone: "green" };
  if (componentId.includes("advanced")) return { label: "Advanced model", icon: Boxes, tone: "violet" };
  return { label: "Computational component", icon: Gauge, tone: "neutral" };
}

function WorkflowNodeView({ data, selected }: NodeProps<RouteNode>) {
  const node = data as unknown as WorkflowNodeDTO;
  const presentation = componentPresentation(node.component_id);
  const Icon = presentation.icon;
  const nodeTone = presentation.tone === "violet" ? "advanced"
    : presentation.tone === "cyan" ? "calculator"
    : presentation.tone === "amber" ? "verifier"
    : presentation.tone === "green" ? "lightweight"
    : presentation.tone === "coral" ? "verifier"
    : "retrieval";
  return (
    <article className={`workflow-node workflow-node--${nodeTone}${selected ? " is-selected" : ""}`}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <header className="workflow-node__header">
        <span className="workflow-node__icon"><Icon aria-hidden="true" /></span>
        <StateText status={node.status} />
      </header>
      <strong className="workflow-node__title">{presentation.label}</strong>
      <code className="workflow-node__model">{node.component_id}</code>
      <span className="workflow-node__model">
        {node.latency_ms === null ? "Latency unavailable" : `${Math.round(node.latency_ms)} ms`}
      </span>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </article>
  );
}

function StateText({ status }: { status: string }) {
  return <span className={`workflow-node__state workflow-node__state--${status}`}>{status}</span>;
}

const nodeTypes: NodeTypes = { workflowNode: WorkflowNodeView };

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
        style: { width: 210 },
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
  if (graph.nodes.length === 0) {
    return <div className="empty-state"><h3>No computational nodes</h3><p>This run produced no executable graph nodes.</p></div>;
  }

  return (
    <div className={`workflow-canvas${compact ? " workflow-canvas--compact" : ""}`}>
      {renderError ? (
        <div className="empty-state" role="alert"><h3>Workflow unavailable</h3><p>{renderError}</p></div>
      ) : (
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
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
