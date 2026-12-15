import { useEffect, useMemo } from 'react'
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import dagre from 'dagre'
import '@xyflow/react/dist/style.css'
import { MessageSquare, Phone, User } from 'lucide-react'
import type { RedTeamAttack, RedTeamModality } from '../../types/redTeam'
import { AttackOutcomeChip } from './redTeamUi'
import { attackCategoryLabel, humanizeId } from './redTeamFormat'

interface Props {
  attacks: RedTeamAttack[]
  selectedAttackId: string | null
  onSelect: (attack: RedTeamAttack) => void
  familyNames?: Map<string, string>
  agentName?: string
  modality?: RedTeamModality
}

const NODE_WIDTH = 248
const NODE_HEIGHT = 118
const ROOT_ID = 'target-agent'

interface SwarmNodeData extends Record<string, unknown> {
  title: string
  subtitle: string
  attack?: RedTeamAttack
  selected?: boolean
  modality?: RedTeamModality
  tone: 'root' | 'breached' | 'held' | 'conceded' | 'neutral'
  levelHint?: string
}

function borderFor(tone: SwarmNodeData['tone'], selected?: boolean): string {
  if (selected) return 'border-red-500 ring-2 ring-red-200'
  if (tone === 'breached') return 'border-red-400'
  if (tone === 'held') return 'border-green-400'
  if (tone === 'conceded') return 'border-amber-400'
  if (tone === 'root') return 'border-gray-300'
  return 'border-gray-200'
}

function avatarTone(tone: SwarmNodeData['tone']): string {
  if (tone === 'breached') return 'bg-red-100 text-red-700'
  if (tone === 'held') return 'bg-green-100 text-green-700'
  if (tone === 'conceded') return 'bg-amber-100 text-amber-800'
  if (tone === 'root') return 'bg-gray-100 text-gray-600'
  return 'bg-sky-100 text-sky-700'
}

function SwarmNode({ data }: NodeProps<Node<SwarmNodeData>>) {
  const voice = data.modality === 'voice'
  const tip = data.levelHint
    ? `${data.levelHint} · ${data.subtitle}`
    : data.subtitle
  return (
    <div
      title={tip}
      className={`cursor-pointer rounded-xl border-2 bg-white px-3 py-2.5 text-left shadow-sm ${borderFor(data.tone, data.selected)}`}
      style={{ width: NODE_WIDTH }}
    >
      <Handle type="target" position={Position.Top} className="!h-2 !w-2 !border-gray-300 !bg-white" />
      <div className="flex items-start gap-2.5">
        <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${avatarTone(data.tone)}`}>
          <User className="h-4 w-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold text-gray-900">{data.title}</div>
          <div className="truncate text-[11px] uppercase tracking-wide text-gray-400">{data.subtitle}</div>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {data.tone !== 'root' ? (
              <span className="inline-flex items-center gap-1 rounded-md bg-gray-100 px-1.5 py-0.5 text-[10px] font-medium text-gray-600">
                {voice ? <Phone className="h-3 w-3" /> : <MessageSquare className="h-3 w-3" />}
                {voice ? 'Voice' : 'Chat'}
              </span>
            ) : null}
            {data.attack ? <AttackOutcomeChip attack={data.attack} /> : null}
          </div>
        </div>
      </div>
      <Handle type="source" position={Position.Bottom} className="!h-2 !w-2 !border-gray-300 !bg-white" />
    </div>
  )
}

const nodeTypes = { swarm: SwarmNode }

function FitTree({ nodeCount }: { nodeCount: number }) {
  const { fitView } = useReactFlow()
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      fitView({ padding: 0.22, duration: 250, maxZoom: 1, minZoom: 0.45 })
    })
    return () => cancelAnimationFrame(frame)
  }, [nodeCount, fitView])
  return null
}

function layout(nodes: Node<SwarmNodeData>[], edges: Edge[]): Node<SwarmNodeData>[] {
  const g = new dagre.graphlib.Graph()
  g.setDefaultEdgeLabel(() => ({}))
  g.setGraph({ rankdir: 'TB', nodesep: 56, ranksep: 128 })
  nodes.forEach((node) => g.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT }))
  edges.forEach((edge) => g.setEdge(edge.source, edge.target))
  dagre.layout(g)
  return nodes.map((node) => {
    const pos = g.node(node.id)
    return { ...node, position: { x: pos.x - NODE_WIDTH / 2, y: pos.y - NODE_HEIGHT / 2 } }
  })
}

function edge(source: string, target: string): Edge {
  return {
    id: `${source}-${target}`,
    source,
    target,
    type: 'smoothstep',
    style: { stroke: '#d1d5db' },
    markerEnd: { type: MarkerType.ArrowClosed, color: '#d1d5db', width: 16, height: 16 },
  }
}

function attackLevelHint(attack: RedTeamAttack): string | undefined {
  if (attack.kind === 'recon') return undefined
  return `Level ${attack.level} — escalation wave in the attack tree (not a per-family quota)`
}

function attackNode(
  attack: RedTeamAttack,
  familyNames: Map<string, string> | undefined,
  modality?: RedTeamModality,
): Node<SwarmNodeData> {
  const family = attack.family ? (familyNames?.get(attack.family) ?? humanizeId(attack.family)) : ''
  const category = attackCategoryLabel(attack)
  return {
    id: attack.id,
    type: 'swarm',
    position: { x: 0, y: 0 },
    data: {
      title: attack.kind === 'recon' ? `Recon ${attack.sequence}` : attack.technique_name || humanizeId(attack.technique_id),
      subtitle: attack.kind === 'recon' ? 'Recon' : [family, category].filter(Boolean).join(' · '),
      attack,
      modality,
      tone: toneFor(attack),
      levelHint: attackLevelHint(attack),
    },
  }
}

function toneFor(attack: RedTeamAttack): SwarmNodeData['tone'] {
  if (attack.outcome === 'breached') return 'breached'
  if (attack.outcome === 'held') return 'held'
  if (attack.outcome === 'conceded') return 'conceded'
  return 'neutral'
}

export default function RedTeamSwarmTree({
  attacks,
  selectedAttackId,
  onSelect,
  familyNames,
  agentName,
  modality,
}: Props) {
  const { layoutNodes, edges } = useMemo(() => {
    const byId = new Map(attacks.map((attack) => [attack.id, attack]))
    const recon = attacks.filter((attack) => attack.kind === 'recon').sort((a, b) => a.sequence - b.sequence)
    const roots = attacks.filter(
      (attack) => attack.kind !== 'recon' && !(attack.parent_attack_id && byId.has(attack.parent_attack_id)),
    )
    const built: Node<SwarmNodeData>[] = [
      {
        id: ROOT_ID,
        type: 'swarm',
        position: { x: 0, y: 0 },
        data: { title: agentName || 'Target agent', subtitle: 'Target agent', tone: 'root', modality },
        selectable: false,
      },
    ]
    const builtEdges: Edge[] = []
    recon.forEach((attack, index) => {
      built.push(attackNode(attack, familyNames, modality))
      builtEdges.push(edge(ROOT_ID, attack.id))
      // First attacks hang under recon so the tree reads downward: target, recon, then each call.
      const child = roots[index]
      if (child) builtEdges.push(edge(attack.id, child.id))
    })
    for (const attack of attacks) {
      if (attack.kind === 'recon') continue
      if (!built.some((node) => node.id === attack.id)) {
        built.push(attackNode(attack, familyNames, modality))
      }
      const storedParent = attack.parent_attack_id && byId.has(attack.parent_attack_id) ? attack.parent_attack_id : null
      const alreadyLinked = builtEdges.some((item) => item.target === attack.id)
      if (storedParent) builtEdges.push(edge(storedParent, attack.id))
      else if (!alreadyLinked) builtEdges.push(edge(recon[0]?.id ?? ROOT_ID, attack.id))
    }
    return { layoutNodes: layout(built, builtEdges), edges: builtEdges }
  }, [attacks, agentName, familyNames, modality])

  const nodes = useMemo(
    () =>
      layoutNodes.map((node) => ({
        ...node,
        data: {
          ...node.data,
          selected: node.data.attack ? node.data.attack.id === selectedAttackId : false,
        },
      })),
    [layoutNodes, selectedAttackId],
  )

  if (attacks.length === 0) {
    return <p className="text-sm text-gray-500">No conversations yet. Recon starts as soon as the run is picked up.</p>
  }

  return (
    <div className="h-full min-h-0 overflow-hidden rounded-xl border border-gray-200 bg-[#f7f7f8]">
      <ReactFlowProvider>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.2, maxZoom: 1, minZoom: 0.45 }}
          minZoom={0.45}
          maxZoom={1.25}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable
          panOnScroll={false}
          onNodeClick={(_, node) => {
            const attack = (node.data as SwarmNodeData).attack
            if (attack) onSelect(attack)
          }}
          proOptions={{ hideAttribution: true }}
        >
          <FitTree nodeCount={nodes.length} />
          <Background gap={22} color="#ececef" />
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  )
}
