import React, { useMemo, useState } from 'react';
import { Empty, Select, Space, Tooltip, Typography } from 'antd';
import { ApiOutlined, NodeIndexOutlined } from '@ant-design/icons';
import type { Triple } from '@/api/ontology';

const { Text } = Typography;

/**
 * OntologyGraph — SVG-based knowledge graph visualization.
 *
 * Renders entities/pages as nodes and triples as directed edges.
 * No heavy graph library dependency — uses a simple circular layout
 * with deterministic positioning (stable across re-renders).
 *
 * Node colors:
 *   - Entity (from has_parent/owns/contains) → blue
 *   - Page (from depends_on/navigates_to) → green
 *   - Isolated (no edges) → gray
 *
 * Edge colors by predicate:
 *   - has_parent → #1677ff (blue)
 *   - depends_on → #52c41a (green)
 *   - navigates_to → #722ed1 (purple)
 *   - owns/contains → #fa8c16 (orange)
 *   - references/has_many → #8c8c8c (gray)
 *   - belongs_to → #eb2f96 (pink)
 */

const PREDICATE_COLORS: Record<string, string> = {
  has_parent: '#1677ff',
  depends_on: '#52c41a',
  navigates_to: '#722ed1',
  owns: '#fa8c16',
  contains: '#fa8c16',
  references: '#8c8c8c',
  has_many: '#8c8c8c',
  belongs_to: '#eb2f96',
};

const NODE_COLORS = {
  entity: '#1677ff',
  page: '#52c41a',
  isolated: '#8c8c8c',
};

interface OntologyGraphProps {
  triples: Triple[];
}

interface GraphNode {
  id: string;
  label: string;
  x: number;
  y: number;
  type: 'entity' | 'page' | 'isolated';
  degree: number;
}

interface GraphEdge {
  source: string;
  target: string;
  predicate: string;
  color: string;
}

const OntologyGraph: React.FC<OntologyGraphProps> = ({ triples }) => {
  const [hoveredNode, setHoveredNode] = useState<string | null>(null);
  const [filterPredicate, setFilterPredicate] = useState<string | undefined>(undefined);

  // Build nodes + edges from triples.
  const { nodes, edges, predicateCounts } = useMemo(() => {
    if (!triples || triples.length === 0) {
      return { nodes: [] as GraphNode[], edges: [] as GraphEdge[], predicateCounts: {} as Record<string, number> };
    }

    const filtered = filterPredicate ? triples.filter((t) => t.predicate === filterPredicate) : triples;

    // Collect all node IDs and their edge degree.
    const nodeDegree = new Map<string, number>();
    const nodeIsEntity = new Set<string>(); // appears as subject/object of has_parent/owns/contains
    const nodeIsPage = new Set<string>(); // appears in depends_on/navigates_to

    const edgeList: GraphEdge[] = [];
    const predCounts: Record<string, number> = {};

    for (const t of filtered) {
      const { subject, predicate, object: obj } = t;
      if (!subject || !obj) continue;

      nodeDegree.set(subject, (nodeDegree.get(subject) || 0) + 1);
      nodeDegree.set(obj, (nodeDegree.get(obj) || 0) + 1);

      if (['has_parent', 'owns', 'contains', 'references', 'has_many', 'belongs_to'].includes(predicate)) {
        nodeIsEntity.add(subject);
        nodeIsEntity.add(obj);
      }
      if (['depends_on', 'navigates_to'].includes(predicate)) {
        nodeIsPage.add(subject);
        nodeIsPage.add(obj);
      }

      predCounts[predicate] = (predCounts[predicate] || 0) + 1;
      edgeList.push({
        source: subject,
        target: obj,
        predicate,
        color: PREDICATE_COLORS[predicate] || '#8c8c8c',
      });
    }

    // Circular layout — deterministic, stable across re-renders.
    const nodeIds = Array.from(nodeDegree.keys()).sort();
    const radius = Math.max(120, nodeIds.length * 18);
    const centerX = radius + 80;
    const centerY = radius + 40;

    const nodeList: GraphNode[] = nodeIds.map((id, i) => {
      const angle = (i / nodeIds.length) * 2 * Math.PI - Math.PI / 2;
      let type: 'entity' | 'page' | 'isolated' = 'isolated';
      if (nodeIsEntity.has(id)) type = 'entity';
      else if (nodeIsPage.has(id)) type = 'page';
      return {
        id,
        label: id,
        x: centerX + radius * Math.cos(angle),
        y: centerY + radius * Math.sin(angle),
        type,
        degree: nodeDegree.get(id) || 0,
      };
    });

    return { nodes: nodeList, edges: edgeList, predicateCounts: predCounts };
  }, [triples, filterPredicate]);

  if (!triples || triples.length === 0) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description="No triples to visualize. Configure ontology first."
      />
    );
  }

  const maxDegree = Math.max(...nodes.map((n) => n.degree), 1);
  const svgWidth = Math.max(600, Math.sqrt(nodes.length) * 200);
  const svgHeight = Math.max(400, Math.sqrt(nodes.length) * 160);

  // Helper to get node by id.
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));

  return (
    <div>
      {/* Filter bar */}
      <Space style={{ marginBottom: 12, width: '100%', justifyContent: 'space-between' }}>
        <Space>
          <NodeIndexOutlined style={{ color: '#1677ff' }} />
          <Text strong>Knowledge Graph</Text>
          <Text type="secondary">({nodes.length} nodes, {edges.length} edges)</Text>
        </Space>
        <Select
          allowClear
          placeholder="Filter by predicate"
          value={filterPredicate}
          onChange={setFilterPredicate}
          style={{ width: 200 }}
          options={Object.entries(predicateCounts).map(([pred, count]) => ({
            value: pred,
            label: `${pred} (${count})`,
          }))}
        />
      </Space>

      {/* Legend */}
      <Space style={{ marginBottom: 12 }} wrap>
        {Object.entries(PREDICATE_COLORS).filter(([p]) => predicateCounts[p]).map(([pred, color]) => (
          <Tooltip key={pred} title={pred}>
            <Space size={4}>
              <div style={{ width: 16, height: 3, background: color, borderRadius: 2 }} />
              <Text type="secondary" style={{ fontSize: 12 }}>{pred}</Text>
            </Space>
          </Tooltip>
        ))}
      </Space>

      {/* SVG graph */}
      <div style={{ border: '1px solid #f0f0f0', borderRadius: 8, overflow: 'auto', background: '#fafafa' }}>
        <svg width={svgWidth} height={svgHeight} style={{ display: 'block' }}>
          {/* Edges (drawn first so nodes are on top) */}
          {edges.map((edge, i) => {
            const src = nodeMap.get(edge.source);
            const tgt = nodeMap.get(edge.target);
            if (!src || !tgt) return null;

            // Shorten the edge so the arrowhead doesn't overlap the node circle.
            const dx = tgt.x - src.x;
            const dy = tgt.y - src.y;
            const dist = Math.sqrt(dx * dx + dy * dy) || 1;
            const srcRadius = 8 + (src.degree / maxDegree) * 8;
            const tgtRadius = 8 + (tgt.degree / maxDegree) * 8;
            const startX = src.x + (dx / dist) * srcRadius;
            const startY = src.y + (dy / dist) * srcRadius;
            const endX = tgt.x - (dx / dist) * (tgtRadius + 4);
            const endY = tgt.y - (dy / dist) * (tgtRadius + 4);

            const isHighlighted = hoveredNode === edge.source || hoveredNode === edge.target;
            const opacity = hoveredNode ? (isHighlighted ? 1 : 0.15) : 0.6;

            return (
              <g key={i} opacity={opacity}>
                <line
                  x1={startX}
                  y1={startY}
                  x2={endX}
                  y2={endY}
                  stroke={edge.color}
                  strokeWidth={isHighlighted ? 2 : 1.5}
                  markerEnd={`url(#arrow-${edge.predicate.replace(/[^a-z]/gi, '')})`}
                />
                {/* Edge label (predicate) at midpoint — only when highlighted */}
                {isHighlighted && (
                  <text
                    x={(startX + endX) / 2}
                    y={(startY + endY) / 2 - 4}
                    textAnchor="middle"
                    fill={edge.color}
                    fontSize={10}
                    fontWeight={600}
                  >
                    {edge.predicate}
                  </text>
                )}
              </g>
            );
          })}

          {/* Arrow markers — one per predicate color */}
          <defs>
            {Object.entries(PREDICATE_COLORS).map(([pred, color]) => (
              <marker
                key={pred}
                id={`arrow-${pred.replace(/[^a-z]/gi, '')}`}
                markerWidth="8"
                markerHeight="8"
                refX="6"
                refY="3"
                orient="auto"
                markerUnits="strokeWidth"
              >
                <path d="M0,0 L6,3 L0,6 Z" fill={color} />
              </marker>
            ))}
          </defs>

          {/* Nodes */}
          {nodes.map((node) => {
            const radius = 8 + (node.degree / maxDegree) * 8;
            const isHighlighted = hoveredNode === node.id;
            const isDimmed = hoveredNode && !isHighlighted && !edges.some(
              (e) => (e.source === hoveredNode && e.target === node.id) ||
                     (e.target === hoveredNode && e.source === node.id),
            );
            const color = NODE_COLORS[node.type];
            const opacity = isDimmed ? 0.3 : 1;

            return (
              <g
                key={node.id}
                opacity={opacity}
                onMouseEnter={() => setHoveredNode(node.id)}
                onMouseLeave={() => setHoveredNode(null)}
                style={{ cursor: 'pointer' }}
              >
                <circle
                  cx={node.x}
                  cy={node.y}
                  r={radius}
                  fill={isHighlighted ? color : '#fff'}
                  stroke={color}
                  strokeWidth={isHighlighted ? 3 : 2}
                />
                <text
                  x={node.x}
                  y={node.y + radius + 14}
                  textAnchor="middle"
                  fill="#333"
                  fontSize={11}
                  fontWeight={isHighlighted ? 700 : 400}
                >
                  {node.label.length > 20 ? node.label.slice(0, 18) + '…' : node.label}
                </text>
                {node.degree > 0 && (
                  <text
                    x={node.x}
                    y={node.y + 4}
                    textAnchor="middle"
                    fill={isHighlighted ? '#fff' : color}
                    fontSize={9}
                    fontWeight={700}
                  >
                    {node.degree}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Node detail on hover */}
      {hoveredNode && (
        <div style={{ marginTop: 8, padding: 8, background: '#e6f4ff', borderRadius: 6, border: '1px solid #91caff' }}>
          <Space>
            <ApiOutlined style={{ color: '#1677ff' }} />
            <Text strong>{hoveredNode}</Text>
            <Text type="secondary">
              ({edges.filter((e) => e.source === hoveredNode || e.target === hoveredNode).length} connections)
            </Text>
          </Space>
        </div>
      )}
    </div>
  );
};

export default OntologyGraph;
