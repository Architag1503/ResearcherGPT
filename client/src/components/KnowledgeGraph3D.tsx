'use client';

import React, { useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Html, Line, OrbitControls } from '@react-three/drei';
import * as THREE from 'three';
import { RotateCcw, Pause, Play, Search, Tag, X } from 'lucide-react';

export interface GraphNode {
  id: string;
  label: string;
  type: 'paper' | 'author' | 'method' | 'dataset' | 'concept' | 'technology' | 'metric' | 'result' | 'institution' | string;
  val?: number;
  color?: string;
}

export interface GraphLink {
  source: string;
  target: string;
  relation?: string;
}

interface KnowledgeGraph3DProps {
  nodes: GraphNode[];
  links: GraphLink[];
  onNodeClick?: (nodeId: string, nodeType: string, nodeLabel: string, nodeColor?: string) => void;
  selectedNodeId?: string | null;
}

type LabelMode = 'smart' | 'all' | 'off';

const TYPE_COLORS: Record<string, string> = {
  paper: '#6366f1',
  author: '#10b981',
  method: '#f59e0b',
  dataset: '#ec4899',
  concept: '#06b6d4',
  keyword: '#06b6d4',
  technology: '#8b5cf6',
  metric: '#14b8a6',
  result: '#22c55e',
  institution: '#3b82f6',
};

const TYPE_LABELS: Record<string, string> = {
  paper: 'Paper',
  author: 'Author',
  method: 'Method',
  dataset: 'Dataset',
  concept: 'Concept',
  keyword: 'Keyword',
  technology: 'Technology',
  metric: 'Metric',
  result: 'Result',
  institution: 'Institution',
};

export function resolveNodeTypeColor(type?: string, fallbackColor?: string): string {
  const key = (type || 'concept').toLowerCase().trim();
  return TYPE_COLORS[key] || fallbackColor || '#06b6d4';
}

const TYPE_SECTOR_ANGLE: Record<string, number> = {
  paper: 0,
  method: 0.4,
  dataset: 1.5,
  concept: 2.6,
  technology: 3.5,
  author: 4.3,
  metric: 5.0,
  result: 5.6,
  institution: 6.0,
};

function hashString(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) / 4294967295;
}

function getEndpointId(endpoint: unknown): string {
  if (typeof endpoint === 'string') return endpoint;
  if (endpoint && typeof endpoint === 'object' && 'id' in endpoint) {
    return String((endpoint as { id: unknown }).id ?? '');
  }
  return String(endpoint ?? '');
}

function truncateLabel(label: string, maxLen: number): string {
  if (!label) return 'Untitled';
  return label.length > maxLen ? `${label.slice(0, maxLen - 1)}…` : label;
}

interface PositionedNode {
  node: GraphNode;
  pos: [number, number, number];
  degree: number;
  radius: number;
  resolvedColor: string;
}

function computeTopologyLayout(
  nodes: GraphNode[],
  links: GraphLink[]
): Map<string, PositionedNode> {
  const result = new Map<string, PositionedNode>();
  if (!nodes || nodes.length === 0) return result;

  const adj = new Map<string, Set<string>>();
  for (const n of nodes) adj.set(n.id, new Set());
  for (const l of links) {
    const s = getEndpointId(l.source);
    const t = getEndpointId(l.target);
    if (adj.has(s) && adj.has(t) && s !== t) {
      adj.get(s)!.add(t);
      adj.get(t)!.add(s);
    }
  }

  // Separate primary hubs (papers + high degree) for balanced initial seeding
  const paperNodes = nodes.filter((n) => (n.type || '').toLowerCase() === 'paper');
  const pos = new Map<string, THREE.Vector3>();

  if (paperNodes.length === 1) {
    pos.set(paperNodes[0].id, new THREE.Vector3(0, 0.4, 0));
  } else {
    const hubRingRadius = Math.max(4.5, Math.min(8.5, 3.2 + paperNodes.length * 0.65));
    paperNodes.forEach((p, idx) => {
      const angle = (idx / Math.max(1, paperNodes.length)) * Math.PI * 2;
      const yOffset = Math.sin(angle * 2) * 1.4;
      pos.set(
        p.id,
        new THREE.Vector3(
          Math.cos(angle) * hubRingRadius,
          yOffset,
          Math.sin(angle) * hubRingRadius
        )
      );
    });
  }

  // Seed remaining nodes around their connected hub centroid + type sector angle
  nodes.forEach((n) => {
    if (pos.has(n.id)) return;
    const neighbors = Array.from(adj.get(n.id) || []);
    const connectedPapers = neighbors
      .map((id) => pos.get(id))
      .filter((v): v is THREE.Vector3 => Boolean(v));

    const h1 = hashString(`${n.id}-a`);
    const h2 = hashString(`${n.id}-b`);
    const typeKey = (n.type || 'concept').toLowerCase();
    const baseSector = TYPE_SECTOR_ANGLE[typeKey] ?? h1 * Math.PI * 2;
    const angle = baseSector + (h1 - 0.5) * 0.9;
    const elev = (h2 - 0.5) * 3.2;

    if (connectedPapers.length > 0) {
      const centroid = new THREE.Vector3();
      connectedPapers.forEach((v) => centroid.add(v));
      centroid.divideScalar(connectedPapers.length);
      const localRadius = connectedPapers.length > 1 ? 1.8 : 3.2 + h2 * 1.4;
      pos.set(
        n.id,
        new THREE.Vector3(
          centroid.x + Math.cos(angle) * localRadius,
          centroid.y + elev,
          centroid.z + Math.sin(angle) * localRadius
        )
      );
    } else {
      const outerRadius = 5.5 + h1 * 4.0;
      pos.set(
        n.id,
        new THREE.Vector3(
          Math.cos(angle) * outerRadius,
          elev,
          Math.sin(angle) * outerRadius
        )
      );
    }
  });

  // Deterministic 3D force refinement
  const ids = nodes.map((n) => n.id);
  const edgePairs: Array<[string, string, boolean]> = [];
  const seenPairs = new Set<string>();
  for (const l of links) {
    const s = getEndpointId(l.source);
    const t = getEndpointId(l.target);
    if (!pos.has(s) || !pos.has(t) || s === t) continue;
    const key = s < t ? `${s}::${t}` : `${t}::${s}`;
    if (seenPairs.has(key)) continue;
    seenPairs.add(key);
    const sNode = nodes.find((x) => x.id === s);
    const tNode = nodes.find((x) => x.id === t);
    const isInterHub =
      (sNode?.type || '').toLowerCase() === 'paper' &&
      (tNode?.type || '').toLowerCase() === 'paper';
    edgePairs.push([s, t, isInterHub]);
  }

  const forces = new Map<string, THREE.Vector3>();
  ids.forEach((id) => forces.set(id, new THREE.Vector3()));

  const delta = new THREE.Vector3();
  const iterations = nodes.length > 80 ? 75 : 110;
  const repulsionK = nodes.length > 50 ? 6.5 : 8.5;

  for (let step = 0; step < iterations; step++) {
    const cooling = Math.max(0.12, 1 - step / iterations);
    ids.forEach((id) => forces.get(id)!.set(0, 0, 0));

    // Pairwise repulsion
    for (let i = 0; i < ids.length; i++) {
      const idA = ids[i];
      const pA = pos.get(idA)!;
      const fA = forces.get(idA)!;
      for (let j = i + 1; j < ids.length; j++) {
        const idB = ids[j];
        const pB = pos.get(idB)!;
        const fB = forces.get(idB)!;

        delta.subVectors(pA, pB);
        let distSq = delta.lengthSq();
        if (distSq < 0.04) {
          delta.set(
            (hashString(`${idA}${step}`) - 0.5) * 0.4 || 0.2,
            0.15,
            (hashString(`${idB}${step}`) - 0.5) * 0.4 || 0.2
          );
          distSq = delta.lengthSq();
        }
        const dist = Math.sqrt(distSq);
        const rep = (repulsionK / Math.max(0.85, distSq)) * 0.35;
        delta.multiplyScalar(rep / dist);
        fA.add(delta);
        fB.sub(delta);
      }
    }

    // Spring attraction along edges
    for (const [s, t, isInterHub] of edgePairs) {
      const pS = pos.get(s)!;
      const pT = pos.get(t)!;
      delta.subVectors(pT, pS);
      const dist = Math.max(0.01, delta.length());
      const restLen = isInterHub ? 6.2 : 3.1;
      const springK = isInterHub ? 0.06 : 0.12;
      const mag = (dist - restLen) * springK;
      delta.multiplyScalar(mag / dist);
      forces.get(s)!.add(delta);
      forces.get(t)!.sub(delta);
    }

    // Center gravity & soft Y flattening for clean widescreen presentation
    for (const id of ids) {
      const p = pos.get(id)!;
      const f = forces.get(id)!;
      f.x -= p.x * 0.032;
      f.y -= p.y * 0.075;
      f.z -= p.z * 0.032;

      const maxStep = 0.7 * cooling;
      if (f.length() > maxStep) {
        f.setLength(maxStep);
      }
      p.add(f);
    }
  }

  // Re-center bounding box around origin & normalize max spread
  const centroid = new THREE.Vector3();
  ids.forEach((id) => centroid.add(pos.get(id)!));
  centroid.divideScalar(ids.length);

  let maxDist = 0;
  ids.forEach((id) => {
    const p = pos.get(id)!;
    p.sub(centroid);
    maxDist = Math.max(maxDist, p.length());
  });
  const scaleFactor = maxDist > 12 ? 12 / maxDist : 1;

  for (const n of nodes) {
    const p = pos.get(n.id)!;
    if (scaleFactor !== 1) p.multiplyScalar(scaleFactor);
    const degree = adj.get(n.id)?.size ?? 0;
    const isPaper = (n.type || '').toLowerCase() === 'paper';
    const baseVal = typeof n.val === 'number' && !Number.isNaN(n.val) ? n.val : 2;
    const radius = Math.min(
      0.66,
      Math.max(0.27, (isPaper ? 0.38 : 0.25) + Math.min(degree, 8) * 0.025 + Math.min(baseVal, 8) * 0.012)
    );
    const resolvedColor = resolveNodeTypeColor(n.type, n.color);

    result.set(n.id, {
      node: n,
      pos: [p.x, p.y, p.z],
      degree,
      radius,
      resolvedColor,
    });
  }

  return result;
}

interface NodeItemProps {
  item: PositionedNode;
  isHovered: boolean;
  isSelected: boolean;
  isNeighbor: boolean;
  hasActiveFocus: boolean;
  isMatch: boolean;
  showLabel: boolean;
  onPointerOver: (id: string) => void;
  onPointerOut: () => void;
  onClick: () => void;
}

function NodeItem({
  item,
  isHovered,
  isSelected,
  isNeighbor,
  hasActiveFocus,
  isMatch,
  showLabel,
  onPointerOver,
  onPointerOut,
  onClick,
}: NodeItemProps) {
  const groupRef = useRef<THREE.Group>(null);
  const { node, pos, radius, resolvedColor } = item;
  const isPaper = (node.type || '').toLowerCase() === 'paper';

  const highlighted = isHovered || isSelected;
  const dimmed = (hasActiveFocus && !highlighted && !isNeighbor) || !isMatch;

  useFrame(({ clock }) => {
    if (!groupRef.current) return;
    const pulse = isSelected ? 1.18 + Math.sin(clock.elapsedTime * 3.2) * 0.05 : isHovered ? 1.16 : 1;
    const currentScale = groupRef.current.scale.x;
    const nextScale = THREE.MathUtils.lerp(currentScale, pulse, 0.18);
    groupRef.current.scale.setScalar(nextScale);
  });

  const opacity = dimmed ? 0.22 : 0.96;

  return (
    <group position={pos}>
      <group ref={groupRef}>
        <mesh
          onPointerOver={(e) => {
            e.stopPropagation();
            document.body.style.cursor = 'pointer';
            onPointerOver(node.id);
          }}
          onPointerOut={(e) => {
            e.stopPropagation();
            document.body.style.cursor = 'auto';
            onPointerOut();
          }}
          onClick={(e) => {
            e.stopPropagation();
            onClick();
          }}
        >
          <sphereGeometry args={[radius, 28, 28]} />
          <meshStandardMaterial
            color={resolvedColor}
            emissive={resolvedColor}
            emissiveIntensity={highlighted ? 0.9 : isNeighbor ? 0.55 : isPaper ? 0.42 : 0.32}
            roughness={0.3}
            metalness={0.22}
            transparent
            opacity={opacity}
          />
        </mesh>

        {(isPaper || highlighted) && (
          <mesh rotation={[Math.PI / 2.2, 0, 0]}>
            <torusGeometry args={[radius * 1.45, 0.025, 12, 48]} />
            <meshBasicMaterial
              color={highlighted ? '#ffffff' : resolvedColor}
              transparent
              opacity={dimmed ? 0.1 : highlighted ? 0.75 : 0.35}
            />
          </mesh>
        )}
      </group>

      {showLabel && !dimmed && (
        <Html position={[0, radius + 0.38, 0]} center style={{ pointerEvents: 'none', userSelect: 'none' }}>
          <div
            className={`px-2 py-0.5 rounded-md text-[10px] font-semibold whitespace-nowrap border backdrop-blur-md transition-all shadow-lg ${
              highlighted
                ? 'bg-zinc-950/95 text-white border-indigo-400/70 scale-105'
                : isNeighbor
                ? 'bg-zinc-950/90 text-zinc-100 border-cyan-500/40'
                : 'bg-zinc-950/80 text-zinc-200 border-zinc-700/70'
            }`}
          >
            {highlighted ? truncateLabel(node.label, 42) : truncateLabel(node.label, 24)}
          </div>
        </Html>
      )}
    </group>
  );
}

interface EdgeItemProps {
  start: [number, number, number];
  end: [number, number, number];
  active: boolean;
  dimmed: boolean;
  color: string;
  isDirectPaperEdge?: boolean;
  isBridgeEdge?: boolean;
}

function EdgeItem({
  start,
  end,
  active,
  dimmed,
  color,
  isDirectPaperEdge = false,
  isBridgeEdge = false,
}: EdgeItemProps) {
  const resolvedColor = active
    ? color
    : isDirectPaperEdge
    ? '#38bdf8'
    : isBridgeEdge
    ? '#818cf8'
    : '#52525b';
  const lineWidth = active
    ? isDirectPaperEdge
      ? 2.6
      : 2.1
    : isDirectPaperEdge
    ? 2.0
    : isBridgeEdge
    ? 1.35
    : 1.0;
  const opacity = dimmed
    ? 0.08
    : active
    ? 0.92
    : isDirectPaperEdge
    ? 0.82
    : isBridgeEdge
    ? 0.62
    : 0.42;

  return (
    <Line
      points={[start, end]}
      color={resolvedColor}
      lineWidth={lineWidth}
      transparent
      opacity={opacity}
    />
  );
}

function GraphScene({
  nodes,
  links,
  hoveredNodeId,
  setHoveredNodeId,
  selectedNodeId,
  setSelectedNodeId,
  filterCategory,
  searchQuery,
  labelMode,
  autoRotate,
  controlsRef,
  onNodeClick,
  onHoverMeta,
}: {
  nodes: GraphNode[];
  links: GraphLink[];
  hoveredNodeId: string | null;
  setHoveredNodeId: (id: string | null) => void;
  selectedNodeId: string | null;
  setSelectedNodeId: (id: string | null) => void;
  filterCategory: string | null;
  searchQuery: string;
  labelMode: LabelMode;
  autoRotate: boolean;
  controlsRef: React.MutableRefObject<React.ComponentRef<typeof OrbitControls> | null>;
  onNodeClick?: (nodeId: string, nodeType: string, nodeLabel: string, nodeColor?: string) => void;
  onHoverMeta: (meta: PositionedNode | null) => void;
}) {
  const positioned = useMemo(() => computeTopologyLayout(nodes, links), [nodes, links]);

  const { paperIdSet, bridgeEntitySet, paperToBridgeMap } = useMemo(() => {
    const papers = new Set<string>();
    for (const n of nodes) {
      if ((n.type || '').toLowerCase() === 'paper') {
        papers.add(n.id);
      }
    }

    const entityToPapers = new Map<string, Set<string>>();
    for (const l of links) {
      const s = getEndpointId(l.source);
      const t = getEndpointId(l.target);
      if (papers.has(s) && !papers.has(t)) {
        if (!entityToPapers.has(t)) entityToPapers.set(t, new Set());
        entityToPapers.get(t)!.add(s);
      } else if (papers.has(t) && !papers.has(s)) {
        if (!entityToPapers.has(s)) entityToPapers.set(s, new Set());
        entityToPapers.get(s)!.add(t);
      }
    }

    const bridges = new Set<string>();
    const pToBridges = new Map<string, Set<string>>();
    entityToPapers.forEach((connectedPapers, entityId) => {
      if (connectedPapers.size >= 2) {
        bridges.add(entityId);
        connectedPapers.forEach((pId) => {
          if (!pToBridges.has(pId)) pToBridges.set(pId, new Set());
          pToBridges.get(pId)!.add(entityId);
        });
      }
    });

    return { paperIdSet: papers, bridgeEntitySet: bridges, paperToBridgeMap: pToBridges };
  }, [nodes, links]);

  const activeFocusId = hoveredNodeId || selectedNodeId;
  const activeNeighborSet = useMemo(() => {
    const set = new Set<string>();
    if (!activeFocusId) return set;
    for (const l of links) {
      const s = getEndpointId(l.source);
      const t = getEndpointId(l.target);
      if (s === activeFocusId) set.add(t);
      if (t === activeFocusId) set.add(s);
    }
    // When focusing a paper, also highlight 2-hop papers connected via shared bridge entities
    if (paperIdSet.has(activeFocusId)) {
      const focusBridges = paperToBridgeMap.get(activeFocusId);
      if (focusBridges) {
        for (const l of links) {
          const s = getEndpointId(l.source);
          const t = getEndpointId(l.target);
          if (focusBridges.has(s) && paperIdSet.has(t) && t !== activeFocusId) {
            set.add(t);
          } else if (focusBridges.has(t) && paperIdSet.has(s) && s !== activeFocusId) {
            set.add(s);
          }
        }
      }
    }
    return set;
  }, [activeFocusId, links, paperIdSet, paperToBridgeMap]);

  // Select clean non-overlapping smart labels
  const smartVisibleIds = useMemo(() => {
    const visible = new Set<string>();
    if (labelMode === 'off') {
      if (activeFocusId) visible.add(activeFocusId);
      return visible;
    }

    if (labelMode === 'all') {
      positioned.forEach((item, id) => {
        if (!filterCategory || (item.node.type || '').toLowerCase() === filterCategory) {
          visible.add(id);
        }
      });
      return visible;
    }

    // Smart mode
    if (activeFocusId && positioned.has(activeFocusId)) {
      visible.add(activeFocusId);
      const neighborItems = Array.from(activeNeighborSet)
        .map((id) => positioned.get(id))
        .filter((item): item is PositionedNode => Boolean(item))
        .sort((a, b) => b.degree - a.degree)
        .slice(0, 10);
      neighborItems.forEach((item) => visible.add(item.node.id));
      return visible;
    }

    // Ambient hubs: pick top papers and high-degree nodes that are spatially separated
    const candidates = Array.from(positioned.values()).sort((a, b) => {
      const aPaper = (a.node.type || '').toLowerCase() === 'paper' ? 1 : 0;
      const bPaper = (b.node.type || '').toLowerCase() === 'paper' ? 1 : 0;
      if (aPaper !== bPaper) return bPaper - aPaper;
      return b.degree - a.degree;
    });

    const chosenPositions: THREE.Vector3[] = [];
    for (const item of candidates) {
      if (visible.size >= 11) break;
      const p = new THREE.Vector3(...item.pos);
      const tooClose = chosenPositions.some((cp) => cp.distanceTo(p) < 2.2);
      if (!tooClose) {
        visible.add(item.node.id);
        chosenPositions.push(p);
      }
    }
    return visible;
  }, [labelMode, activeFocusId, activeNeighborSet, positioned, filterCategory]);

  const trimmedQuery = searchQuery.trim().toLowerCase();
  const isNodeMatch = (node: GraphNode) => {
    const typeLower = (node.type || '').toLowerCase();
    const matchesCategory = !filterCategory || typeLower === filterCategory;
    const matchesQuery =
      !trimmedQuery ||
      node.label.toLowerCase().includes(trimmedQuery) ||
      typeLower.includes(trimmedQuery);
    return matchesCategory && matchesQuery;
  };

  return (
    <>
      <ambientLight intensity={0.65} />
      <directionalLight position={[12, 16, 10]} intensity={1.15} color="#ffffff" />
      <pointLight position={[-10, -8, -10]} intensity={0.65} color="#06b6d4" />
      <pointLight position={[10, 6, -12]} intensity={0.75} color="#6366f1" />

      <gridHelper args={[28, 24, '#1f2937', '#111827']} position={[0, -6.5, 0]} />

      <OrbitControls
        ref={(instance) => {
          controlsRef.current = instance;
        }}
        enableDamping
        dampingFactor={0.07}
        rotateSpeed={0.65}
        zoomSpeed={0.85}
        minDistance={5}
        maxDistance={42}
        autoRotate={autoRotate && !activeFocusId}
        autoRotateSpeed={0.45}
      />

      {links.map((link, idx) => {
        const sId = getEndpointId(link.source);
        const tId = getEndpointId(link.target);
        const sItem = positioned.get(sId);
        const tItem = positioned.get(tId);
        if (!sItem || !tItem) return null;

        const bothMatch = isNodeMatch(sItem.node) && isNodeMatch(tItem.node);
        const isDirectPaperEdge = paperIdSet.has(sId) && paperIdSet.has(tId);
        const isBridgeEdge =
          (paperIdSet.has(sId) && bridgeEntitySet.has(tId)) ||
          (paperIdSet.has(tId) && bridgeEntitySet.has(sId));

        const focusBridges = activeFocusId && paperIdSet.has(activeFocusId)
          ? paperToBridgeMap.get(activeFocusId)
          : undefined;
        const connectsViaBridge = Boolean(
          focusBridges &&
            ((focusBridges.has(sId) && paperIdSet.has(tId)) ||
              (focusBridges.has(tId) && paperIdSet.has(sId)))
        );

        const connectsActive = Boolean(
          activeFocusId && (sId === activeFocusId || tId === activeFocusId || connectsViaBridge)
        );
        const dimmed = !bothMatch || Boolean(activeFocusId && !connectsActive);
        const edgeColor =
          activeFocusId === sId
            ? sItem.resolvedColor
            : activeFocusId === tId
            ? tItem.resolvedColor
            : connectsViaBridge
            ? '#38bdf8'
            : '#6366f1';

        return (
          <EdgeItem
            key={`${sId}-${tId}-${idx}`}
            start={sItem.pos}
            end={tItem.pos}
            active={connectsActive}
            dimmed={dimmed}
            color={edgeColor}
            isDirectPaperEdge={isDirectPaperEdge}
            isBridgeEdge={isBridgeEdge}
          />
        );
      })}

      {Array.from(positioned.values()).map((item) => {
        const id = item.node.id;
        return (
          <NodeItem
            key={id}
            item={item}
            isHovered={hoveredNodeId === id}
            isSelected={selectedNodeId === id}
            isNeighbor={activeNeighborSet.has(id)}
            hasActiveFocus={Boolean(activeFocusId)}
            isMatch={isNodeMatch(item.node)}
            showLabel={smartVisibleIds.has(id)}
            onPointerOver={(nodeId) => {
              setHoveredNodeId(nodeId);
              onHoverMeta(positioned.get(nodeId) || null);
            }}
            onPointerOut={() => {
              setHoveredNodeId(null);
              onHoverMeta(selectedNodeId ? positioned.get(selectedNodeId) || null : null);
            }}
            onClick={() => {
              setSelectedNodeId(id);
              onHoverMeta(item);
              if (onNodeClick) {
                onNodeClick(id, item.node.type, item.node.label, item.resolvedColor);
              }
            }}
          />
        );
      })}
    </>
  );
}

export default function KnowledgeGraph3D({
  nodes,
  links,
  onNodeClick,
  selectedNodeId: externalSelectedNodeId,
}: KnowledgeGraph3DProps) {
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [internalSelectedId, setInternalSelectedId] = useState<string | null>(null);
  const [filterCategory, setFilterCategory] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [labelMode, setLabelMode] = useState<LabelMode>('smart');
  const [autoRotate, setAutoRotate] = useState(true);
  const [activeMeta, setActiveMeta] = useState<PositionedNode | null>(null);
  const controlsRef = useRef<React.ComponentRef<typeof OrbitControls> | null>(null);

  const selectedNodeId = externalSelectedNodeId !== undefined ? externalSelectedNodeId : internalSelectedId;

  const categoryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const n of nodes) {
      const cat = (n.type || 'concept').toLowerCase();
      counts.set(cat, (counts.get(cat) || 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  }, [nodes]);

  const handleResetView = () => {
    setInternalSelectedId(null);
    setHoveredNodeId(null);
    setActiveMeta(null);
    if (controlsRef.current) {
      controlsRef.current.reset();
    }
  };

  const cycleLabelMode = () => {
    setLabelMode((prev) => (prev === 'smart' ? 'all' : prev === 'all' ? 'off' : 'smart'));
  };

  if (!nodes || nodes.length === 0) {
    return (
      <div className="w-full h-[540px] rounded-xl border border-zinc-800 bg-zinc-950 flex flex-col items-center justify-center text-center p-8">
        <div className="w-12 h-12 rounded-2xl bg-indigo-500/10 border border-indigo-500/25 flex items-center justify-center mb-4">
          <Tag className="w-5 h-5 text-indigo-400" />
        </div>
        <h4 className="text-sm font-semibold text-zinc-200 mb-1">No Knowledge Graph Nodes Yet</h4>
        <p className="text-xs text-zinc-500 max-w-md leading-relaxed">
          Upload papers or run the Multi-Agent research generator, then click{' '}
          <span className="text-zinc-300 font-medium">Re-index Graph</span> to map papers, methods, datasets, and concepts in 3D.
        </p>
      </div>
    );
  }

  return (
    <div className="relative w-full h-[540px] rounded-xl overflow-hidden border border-zinc-800 bg-[#050508] select-none">
      {/* Top-Left Search & Dynamic Type Filter Bar */}
      <div className="absolute top-3 left-3 z-20 flex flex-col gap-2 max-w-[66%] pointer-events-auto">
        <div className="flex items-center gap-1.5 bg-zinc-950/90 backdrop-blur-md border border-zinc-800 rounded-lg px-2.5 h-8 shadow-lg w-64">
          <Search className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
          <input
            type="text"
            placeholder="Filter nodes, methods, papers..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-transparent text-xs text-zinc-200 placeholder-zinc-500 focus:outline-none"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery('')}
              className="text-zinc-500 hover:text-zinc-300"
              aria-label="Clear filter"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          <button
            onClick={() => setFilterCategory(null)}
            className={`px-2 py-1 rounded-md text-[10px] font-semibold border transition-colors ${
              filterCategory === null
                ? 'bg-zinc-100 text-zinc-950 border-zinc-100'
                : 'bg-zinc-950/85 text-zinc-400 border-zinc-800 hover:border-zinc-700 hover:text-zinc-200'
            }`}
          >
            All ({nodes.length})
          </button>
          {categoryCounts.map(([cat, count]) => {
            const active = filterCategory === cat;
            const color = resolveNodeTypeColor(cat);
            return (
              <button
                key={cat}
                onClick={() => setFilterCategory(active ? null : cat)}
                className={`px-2 py-1 rounded-md text-[10px] font-semibold border flex items-center gap-1.5 transition-colors ${
                  active
                    ? 'bg-zinc-900 text-white border-zinc-600'
                    : 'bg-zinc-950/85 text-zinc-400 border-zinc-800 hover:border-zinc-700 hover:text-zinc-200'
                }`}
              >
                <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: color }} />
                <span>{TYPE_LABELS[cat] || cat}</span>
                <span className="text-zinc-500">{count}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Top-Right Controls & Telemetry */}
      <div className="absolute top-3 right-3 z-20 flex flex-wrap items-center justify-end gap-1.5 pointer-events-auto">
        <div className="px-2.5 h-8 rounded-lg bg-zinc-950/90 backdrop-blur-md border border-zinc-800 text-[10px] font-mono text-zinc-400 flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
          <span>{nodes.length} nodes</span>
          <span className="text-zinc-700">·</span>
          <span>{links.length} links</span>
        </div>

        <button
          onClick={cycleLabelMode}
          className="px-2.5 h-8 rounded-lg bg-zinc-950/90 hover:bg-zinc-900 border border-zinc-800 text-[11px] font-medium text-zinc-300 transition-colors"
          title="Cycle label density"
        >
          Labels: <span className="text-indigo-400 capitalize">{labelMode}</span>
        </button>

        <button
          onClick={() => setAutoRotate((r) => !r)}
          className={`px-2.5 h-8 rounded-lg border text-[11px] font-medium flex items-center gap-1 transition-colors ${
            autoRotate
              ? 'bg-indigo-500/15 border-indigo-500/40 text-indigo-300'
              : 'bg-zinc-950/90 border-zinc-800 text-zinc-400 hover:text-zinc-200'
          }`}
          title={autoRotate ? 'Pause rotation' : 'Resume rotation'}
        >
          {autoRotate ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}
          <span className="hidden sm:inline">{autoRotate ? 'Orbiting' : 'Paused'}</span>
        </button>

        <button
          onClick={handleResetView}
          className="px-2.5 h-8 rounded-lg bg-zinc-950/90 hover:bg-zinc-900 border border-zinc-800 text-[11px] font-medium text-zinc-300 flex items-center gap-1 transition-colors"
          title="Reset camera"
        >
          <RotateCcw className="w-3 h-3" />
          <span className="hidden sm:inline">Reset</span>
        </button>
      </div>

      {/* Bottom-Left Active Node Preview */}
      {activeMeta ? (
        <div className="absolute bottom-3 left-3 z-20 max-w-sm bg-zinc-950/92 backdrop-blur-md border border-zinc-800 rounded-xl px-3.5 py-2.5 shadow-xl pointer-events-none">
          <div className="flex items-center gap-2 mb-1">
            <span
              className="w-2 h-2 rounded-full shrink-0"
              style={{ backgroundColor: activeMeta.resolvedColor }}
            />
            <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
              {TYPE_LABELS[(activeMeta.node.type || '').toLowerCase()] || activeMeta.node.type}
            </span>
            <span className="text-[10px] text-zinc-600">·</span>
            <span className="text-[10px] text-zinc-400 font-mono">
              {activeMeta.degree} {activeMeta.degree === 1 ? 'link' : 'links'}
            </span>
          </div>
          <p className="text-xs font-semibold text-zinc-100 leading-snug line-clamp-2">
            {activeMeta.node.label}
          </p>
          <p className="text-[10px] text-indigo-400 mt-1">
            Click node to open interactive learning breakdown →
          </p>
        </div>
      ) : (
        <div className="absolute bottom-3 left-3 z-20 px-3 py-1.5 rounded-lg bg-zinc-950/75 border border-zinc-800/80 text-[10px] text-zinc-500 pointer-events-none">
          Drag to orbit · Scroll to zoom · Click any node to open Learning Inspector
        </div>
      )}

      {/* Three.js Canvas */}
      <Canvas
        camera={{ position: [0, 3.5, 19], fov: 46 }}
        dpr={[1, 2]}
        onPointerMissed={() => {
          setInternalSelectedId(null);
          setActiveMeta(null);
        }}
      >
        <color attach="background" args={['#050508']} />
        <GraphScene
          nodes={nodes}
          links={links}
          hoveredNodeId={hoveredNodeId}
          setHoveredNodeId={setHoveredNodeId}
          selectedNodeId={selectedNodeId}
          setSelectedNodeId={setInternalSelectedId}
          filterCategory={filterCategory}
          searchQuery={searchQuery}
          labelMode={labelMode}
          autoRotate={autoRotate}
          controlsRef={controlsRef}
          onNodeClick={onNodeClick}
          onHoverMeta={setActiveMeta}
        />
      </Canvas>
    </div>
  );
}
