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
      <p className="text-sm text-[#5d7166] py-6 text-center border border-dashed border-[#d9e1d8] rounded-lg">
        No evidence collected yet to map.
      </p>
    );
  }

  const copyTargets = new Set(
    edges.filter((e) => e.edge_type !== 'PROBABLE_DEPENDENCE').map((e) => e.target),
  );
  const softLinkCount = edges.filter((e) => e.edge_type === 'PROBABLE_DEPENDENCE').length;
  const roots = nodes.filter((n) => !copyTargets.has(n.id));
  const copies = nodes.filter((n) => copyTargets.has(n.id));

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
      <p className="text-xs text-[#5d7166]">
        Green boxes have no confirmed duplicate link. Amber boxes are linked copies or derivations.
        Dashed violet links indicate probable dependence, not confirmed copies. Click any box to
        inspect it.
      </p>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#5d7166]">
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-sm bg-[#17685b]" /> Original proof ({roots.length})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-sm bg-[#A86516]" /> Repeated copy ({copies.length})
          </span>
          {softLinkCount > 0 && (
            <span className="inline-flex items-center gap-1.5">
              <span className="w-4 border-t-2 border-dashed border-[#6955A4]" /> Probable dependence (
              {softLinkCount})
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.15).toFixed(2))))}
            className="rounded border border-[#c9d2ca] bg-white px-2 py-0.5 hover:bg-[#f4f5f1]"
            aria-label="Zoom out map"
          >
            −
          </button>
          <span className="font-mono-id w-11 text-center">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2, Number((z + 0.15).toFixed(2))))}
            className="rounded border border-[#c9d2ca] bg-white px-2 py-0.5 hover:bg-[#f4f5f1]"
            aria-label="Zoom in map"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => setZoom(1)}
            className="rounded border border-[#c9d2ca] bg-white px-2 py-0.5 hover:bg-[#f4f5f1]"
          >
            Reset
          </button>
        </div>
      </div>

      <div className="overflow-auto rounded-xl border border-[#dce2da] bg-[#fafbf8] p-2">
        <svg
          role="group"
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
            const isCopy = copyTargets.has(node.id);
            const fill = isCopy ? '#FFF8EE' : '#eff7f4';
            const stroke = isCopy ? '#A86516' : '#17685b';
            return (
              <g
                key={node.id}
                transform={`translate(${pos.x - 66}, ${pos.y - 22})`}
                role="button"
                aria-label={`${formatProvider(node.provider)} ${formatSignalType(node.signal_type)}`}
                tabIndex={0}
                onClick={() => onSelectNode(node.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelectNode(node.id);
                  }
                }}
                className="cursor-pointer"
              >
                <rect width="132" height="44" rx="8" fill={fill} stroke={stroke} strokeWidth="1.5" />
                <text x="9" y="18" fontSize="10" fontWeight="600" fill="#17232B">
                  {formatProvider(node.provider).split(' ')[0]}
                </text>
                <text x="9" y="33" fontSize="9.5" fill="#5d7166">
                  {formatSignalType(node.signal_type).slice(0, 20)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <details className="rounded-lg border border-[#dce2da] bg-white p-3">
        <summary className="text-xs font-medium cursor-pointer text-[#5d7166]">
          Technical connection list ({edges.length} links across {nodes.length} items)
        </summary>
        {edges.length === 0 ? (
          <p className="text-xs text-[#5d7166] mt-2">
            No duplicate or dependence links were detected; this does not establish independence.
          </p>
        ) : (
          <div className="overflow-x-auto mt-2">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#dce2da] text-[#5d7166]">
                  <th className="py-1.5 pr-3">Link Type</th>
                  <th className="py-1.5 pr-3">From</th>
                  <th className="py-1.5 pr-3">To</th>
                  <th className="py-1.5">Why linked</th>
                </tr>
              </thead>
              <tbody>
                {edges.map((e, i) => (
                  <tr key={`${e.source}-${e.target}-${i}`} className="border-b border-[#eef1ec]">
                    <td className="py-1.5 pr-3 font-mono-id">{e.edge_type}</td>
                    <td className="py-1.5 pr-3 font-mono-id">{e.source.slice(0, 8)}…</td>
                    <td className="py-1.5 pr-3 font-mono-id">{e.target.slice(0, 8)}…</td>
                    <td className="py-1.5 text-[#5d7166]">{e.rationale}</td>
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
