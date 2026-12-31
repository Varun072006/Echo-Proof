import { useState } from 'react';
import type { LineageEdge, LineageNode } from '../api/client';
import { formatProvider, formatSignalType } from '../utils/labels';

interface LineageGraphViewProps {
  nodes: LineageNode[];
  edges: LineageEdge[];
  onSelectNode: (nodeId: string) => void;
}

export function LineageGraphView({ nodes, edges, onSelectNode }: LineageGraphViewProps) {
  const [zoom, setZoom] = useState(1);

  if (nodes.length === 0) {
    return (
      <p className="text-sm text-[#5D6C73] py-6 text-center border border-dashed border-[#E1DFDA] rounded-lg">
        No evidence collected yet to map.
      </p>
    );
  }

  const copyTargets = new Set(edges.map((e) => e.target));
  const roots = nodes.filter((n) => !n.origin_observation_id && !copyTargets.has(n.id));
  const copies = nodes.filter((n) => n.origin_observation_id || copyTargets.has(n.id));

  const positions = new Map<string, { x: number; y: number }>();
  const colWidth = 152;
  const maxRow = Math.max(roots.length, copies.length, 1);
  const svgWidth = Math.max(640, maxRow * colWidth + 60);
  const svgHeight = copies.length > 0 ? 280 : 140;

  roots.forEach((n, idx) => {
    positions.set(n.id, { x: 85 + idx * colWidth, y: 65 });
  });
  copies.forEach((n, idx) => {
    positions.set(n.id, { x: 85 + idx * colWidth, y: 205 });
  });

  return (
    <div className="space-y-3">
      <p className="text-xs text-[#5D6C73]">
        Green boxes are <strong>original pieces of proof</strong>. Amber boxes below are{' '}
        <strong>repeated copies</strong> that we automatically ignore so they can&apos;t inflate confidence.
        Click any box to inspect it.
      </p>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#5D6C73]">
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-sm bg-[#087E83]" /> Original proof ({roots.length})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-sm bg-[#A86516]" /> Repeated copy ({copies.length})
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.15).toFixed(2))))}
            className="rounded border border-[#C9C6BE] bg-white px-2 py-0.5 hover:bg-[#F6F5F2]"
            aria-label="Zoom out map"
          >
            −
          </button>
          <span className="font-mono-id w-11 text-center">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2, Number((z + 0.15).toFixed(2))))}
            className="rounded border border-[#C9C6BE] bg-white px-2 py-0.5 hover:bg-[#F6F5F2]"
            aria-label="Zoom in map"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => setZoom(1)}
            className="rounded border border-[#C9C6BE] bg-white px-2 py-0.5 hover:bg-[#F6F5F2]"
          >
            Reset
          </button>
        </div>
      </div>

      <div className="overflow-auto rounded-xl border border-[#E1DFDA] bg-[#FAF9F6] p-2">
        <svg
          role="img"
          aria-label="Proof origin map showing original observations and repeated copies"
          width={Math.round(svgWidth * zoom)}
          height={Math.round(svgHeight * zoom)}
          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
          className="block"
        >
          {edges.map((edge, idx) => {
            const s = positions.get(edge.source);
            const t = positions.get(edge.target);
            if (!s || !t) return null;
            const isSoft = edge.edge_type === 'PROBABLE_DEPENDENCE';
            return (
              <line
                key={`${edge.source}-${edge.target}-${idx}`}
                x1={s.x}
                y1={s.y + 20}
                x2={t.x}
                y2={t.y - 20}
                stroke={isSoft ? '#6955A4' : '#A86516'}
                strokeWidth={1.6}
                strokeDasharray={isSoft ? '4 4' : undefined}
              />
            );
          })}

          {nodes.map((node) => {
            const pos = positions.get(node.id);
            if (!pos) return null;
            const isCopy = Boolean(node.origin_observation_id) || copyTargets.has(node.id);
            const fill = isCopy ? '#FFF8EE' : '#EFF9F9';
            const stroke = isCopy ? '#A86516' : '#087E83';
            return (
              <g
                key={node.id}
                transform={`translate(${pos.x - 66}, ${pos.y - 22})`}
                role="button"
                tabIndex={0}
                onClick={() => onSelectNode(node.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') onSelectNode(node.id);
                }}
                className="cursor-pointer"
              >
                <rect width="132" height="44" rx="8" fill={fill} stroke={stroke} strokeWidth="1.5" />
                <text x="9" y="18" fontSize="10" fontWeight="600" fill="#17232B">
                  {formatProvider(node.provider).split(' ')[0]}
                </text>
                <text x="9" y="33" fontSize="9.5" fill="#5D6C73">
                  {formatSignalType(node.signal_type).slice(0, 20)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <details className="rounded-lg border border-[#E1DFDA] bg-white p-3">
        <summary className="text-xs font-medium cursor-pointer text-[#5D6C73]">
          Technical connection list ({edges.length} links across {nodes.length} items)
        </summary>
        {edges.length === 0 ? (
          <p className="text-xs text-[#5D6C73] mt-2">
            Every collected item is currently independent (no duplicate links detected).
          </p>
        ) : (
          <div className="overflow-x-auto mt-2">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#E1DFDA] text-[#5D6C73]">
                  <th className="py-1.5 pr-3">Link Type</th>
                  <th className="py-1.5 pr-3">From</th>
                  <th className="py-1.5 pr-3">To</th>
                  <th className="py-1.5">Why linked</th>
                </tr>
              </thead>
              <tbody>
                {edges.map((e, i) => (
                  <tr key={`${e.source}-${e.target}-${i}`} className="border-b border-[#EFECE6]">
                    <td className="py-1.5 pr-3 font-mono-id">{e.edge_type}</td>
                    <td className="py-1.5 pr-3 font-mono-id">{e.source.slice(0, 8)}…</td>
                    <td className="py-1.5 pr-3 font-mono-id">{e.target.slice(0, 8)}…</td>
                    <td className="py-1.5 text-[#5D6C73]">{e.rationale}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </div>
  );
}
