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
import { StatePill } from "./ui";

type RouteNode = Node<Record<string, unknown>, "workflowNode">;

function componentPresentation(componentId: string): {
  label: string;
  role: string;
  icon: typeof Boxes;
  variant: string;
} {
  if (componentId.includes("calculator")) {
    return { label: "Deterministic calculator", role: "Deterministic tool", icon: Calculator, variant: "calculator" };
  }
  if (componentId.includes("retriever") || componentId.includes("ingestion")) {
    return { label: "TF-IDF retrieval", role: "Lexical retrieval", icon: FileSearch, variant: "retrieval" };
  }
  if (componentId.includes("vision")) {
    return { label: "Vision handler", role: "Multimodal", icon: Eye, variant: "vision" };
  }
  if (componentId.includes("verifier")) {
    return { label: "Task verifier", role: "Verification", icon: ShieldCheck, variant: "verifier" };
  }
  if (componentId.includes("lightweight")) {
    return { label: "Lightweight model", role: "Fast synthesis", icon: Sparkles, variant: "lightweight" };
  }
  if (componentId.includes("advanced")) {
    return { label: "Advanced model", role: "Reasoning / escalation", icon: Boxes, variant: "advanced" };
  }
  return { label: "Computational component", role: "Component", icon: Gauge, variant: "retrieval" };
}

function WorkflowNodeView({ data, selected }: NodeProps<RouteNode>): ReactElement {
  const node = data as unknown as WorkflowNodeDTO;
  const presentation = componentPresentation(node.component_id);
  const Icon = presentation.icon;
  return (
    <article className={`workflow-node workflow-node--${presentation.variant}${selected ? " is-selected" : ""}`}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className="workflow-node__top">
        <span className="workflow-node__role">
          <Icon aria-hidden="true" />
          <span>{presentation.role}</span>
        </span>
        <StatePill state={node.status} />
      </div>
      <strong className="workflow-node__title">{presentation.label}</strong>
      <div className="workflow-node__meta">
        <span>{node.component_id}</span>
        <span>{node.latency_ms === null ? "Unknown" : `${Math.round(node.latency_ms)} ms`}</span>
      </div>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </article>
  );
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
}): ReactElement {
  const nodes = useMemo<RouteNode[]>(() => {
    if (!graph) return [];
    const stages = new Map<string, number>();
    return graph.nodes.map((node) => {
      const depth = node.dependencies.length === 0
        ? 0
        : Math.min(
            5,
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
        position: { x: 40 + depth * 300, y: 40 + lane * 155 },
        data: node as unknown as Record<string, unknown>,
        style: { width: 248 },
      };
    });
  }, [graph]);

  const edges = useMemo<Edge[]>(() => {
    if (!graph) return [];
    return graph.edges.map((edge, index) => {
      const isControl = edge.target.startsWith("verify") || edge.target.includes("_esc");
      return {
        id: `${edge.source}-${edge.target}-${index}`,
        source: edge.source,
        target: edge.target,
        label: edge.binding ?? undefined,
        type: "smoothstep",
        animated: isControl,
        style: {
          stroke: isControl ? "var(--accent-secondary)" : "var(--accent-primary)",
          strokeWidth: 2,
          strokeDasharray: isControl ? "6 4" : undefined,
        },
      };
    });
  }, [graph]);

  const [renderError, setRenderError] = useState<string | null>(null);
  useEffect(() => setRenderError(null), [graph]);

  if (!graph) {
    return (
      <div className="empty-state">
        <h3>No workflow available</h3>
        <p>Run an inference request or select a stored run to inspect its directed acyclic graph.</p>
      </div>
    );
  }
  if (graph.nodes.length === 0) {
    return (
      <div className="empty-state">
        <h3>No computational nodes</h3>
        <p>This run produced no executable graph nodes.</p>
      </div>
    );
  }

  const singleNodeCanvas = compact || graph.nodes.length <= 1;

  return (
    <div className={`workflow-canvas${singleNodeCanvas ? " workflow-canvas--compact" : ""}`}>
      {renderError ? (
        <div className="empty-state" role="alert">
          <h3>Workflow unavailable</h3>
          <p>{renderError}</p>
        </div>
      ) : (
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: singleNodeCanvas ? 0.35 : 0.2, minZoom: 0.4, maxZoom: 1.15 }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable
          onNodeClick={(_event, node) => onSelectNode?.(node.data as unknown as WorkflowNodeDTO)}
          minZoom={0.3}
          maxZoom={1.5}
        >
          <Background gap={20} size={1} />
          <Controls showInteractive={false} />
          {!singleNodeCanvas ? <MiniMap pannable zoomable /> : null}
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
