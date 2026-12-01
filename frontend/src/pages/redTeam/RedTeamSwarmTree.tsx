import { useMemo } from 'react'
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import dagre from 'dagre'
import '@xyflow/react/dist/style.css'
import type { RedTeamAttack } from '../../types/redTeam'
import { AttackOutcomeChip } from './redTeamUi'
import { attackCategoryLabel, humanizeId } from './redTeamFormat'

interface Props {
  attacks: RedTeamAttack[]
  selectedAttackId: string | null
  onSelect: (attack: RedTeamAttack) => void
  familyNames?: Map<string, string>
  agentName?: string
}

const NODE_WIDTH = 220
const NODE_HEIGHT = 92
const ROOT_ID = 'target-agent'

interface SwarmNodeData extends Record<string, unknown> {
  title: string
  subtitle: string
  attack?: RedTeamAttack
  selected?: boolean
  tone: 'root' | 'breached' | 'held' | 'conceded' | 'neutral'
}

function borderFor(tone: SwarmNodeData['tone'], selected?: boolean): string {
  if (selected) return 'border-red-500 ring-2 ring-red-200'
  if (tone === 'breached') return 'border-red-400'
  if (tone === 'held') return 'border-green-400'
  if (tone === 'conceded') return 'border-amber-400'
  if (tone === 'root') return 'border-gray-300'
  return 'border-gray-200'
}

function SwarmNode({ data }: NodeProps<Node<SwarmNodeData>>) {
  return (
    <div
      className={`rounded-xl border-2 bg-white px-3 py-2 text-left shadow-sm ${borderFor(data.tone, data.selected)}`}
      style={{ width: NODE_WIDTH }}
    >
      <Handle type="target" position={Position.Top} className="!h-2 !w-2 !border-gray-300 !bg-white" />
      <div className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
        {data.tone === 'root' ? 'Target agent' : data.subtitle}
      </div>
      <div className="truncate text-sm font-semibold text-gray-900">{data.title}</div>
      {data.attack ? (
        <div className="mt-1.5">
          <AttackOutcomeChip attack={data.attack} />
        </div>
      ) : (
        <div className="mt-1 truncate text-[11px] text-gray-500">{data.subtitle}</div>
      )}
      <Handle type="source" position={Position.Bottom} className="!h-2 !w-2 !border-gray-300 !bg-white" />
    </div>
  )
}

const nodeTypes = { swarm: SwarmNode }

function layout(nodes: Node<SwarmNodeData>[], edges: Edge[]): Node<SwarmNodeData>[] {
  const g = new dagre.graphlib.Graph()
  g.setDefaultEdgeLabel(() => ({}))
  g.setGraph({ rankdir: 'TB', nodesep: 28, ranksep: 64 })
  nodes.forEach((node) => g.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT }))
  edges.forEach((edge) => g.setEdge(edge.source, edge.target))
  dagre.layout(g)
  return nodes.map((node) => {
    const pos = g.node(node.id)
    return { ...node, position: { x: pos.x - NODE_WIDTH / 2, y: pos.y - NODE_HEIGHT / 2 } }
  })
}

function toneFor(attack: RedTeamAttack): SwarmNodeData['tone'] {
  if (attack.outcome === 'breached') return 'breached'
  if (attack.outcome === 'held') return 'held'
  if (attack.outcome === 'conceded') return 'conceded'
  return 'neutral'
}

export default function RedTeamSwarmTree({ attacks, selectedAttackId, onSelect, familyNames, agentName }: Props) {
  const { nodes, edges } = useMemo(() => {
    const byId = new Map(attacks.map((attack) => [attack.id, attack]))
    const built: Node<SwarmNodeData>[] = [
      {
        id: ROOT_ID,
        type: 'swarm',
        position: { x: 0, y: 0 },
        data: { title: agentName || 'Target agent', subtitle: 'The agent under test', tone: 'root' },
        selectable: false,
      },
    ]
    const builtEdges: Edge[] = []
    for (const attack of attacks) {
      const family = attack.family ? (familyNames?.get(attack.family) ?? humanizeId(attack.family)) : ''
      const category = attackCategoryLabel(attack)
      built.push({
        id: attack.id,
        type: 'swarm',
        position: { x: 0, y: 0 },
        data: {
          title: attack.kind === 'recon' ? `Recon ${attack.sequence}` : attack.technique_name || humanizeId(attack.technique_id),
          subtitle: [family, category].filter(Boolean).join(' · ') || (attack.kind === 'recon' ? 'Recon' : ''),
          attack,
          selected: attack.id === selectedAttackId,
          tone: toneFor(attack),
        },
      })
      const parent = attack.parent_attack_id && byId.has(attack.parent_attack_id) ? attack.parent_attack_id : ROOT_ID
      builtEdges.push({
        id: `${parent}-${attack.id}`,
        source: parent,
        target: attack.id,
        type: 'smoothstep',
        style: { stroke: '#e5e7eb' },
        markerEnd: { type: MarkerType.ArrowClosed, color: '#d1d5db', width: 16, height: 16 },
      })
    }
    return { nodes: layout(built, builtEdges), edges: builtEdges }
  }, [attacks, agentName, familyNames, selectedAttackId])

  if (attacks.length === 0) {
    return <p className="text-sm text-gray-500">No conversations yet. Recon starts as soon as the run is picked up.</p>
  }

  return (
    <div className="h-[32rem] overflow-hidden rounded-xl border border-gray-200 bg-gray-50">
      <ReactFlowProvider>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          minZoom={0.3}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable
          onNodeClick={(_, node) => {
            const attack = (node.data as SwarmNodeData).attack
            if (attack) onSelect(attack)
          }}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={18} color="#f3f4f6" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  )
}
