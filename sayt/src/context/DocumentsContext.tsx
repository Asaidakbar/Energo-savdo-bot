import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { addDecision, loadDecisions } from '../lib/decisions'
import type { Decision, DecisionCategory } from '../types'

interface CreateDecisionInput {
  title: string
  meta: string
  category: DecisionCategory
  contentHtml: string
  fileName?: string
  createdBy: string
}

interface DocumentsContextValue {
  decisions: Decision[]
  selectedId: string | null
  selectDecision: (id: string) => void
  clearSelection: () => void
  createDecision: (input: CreateDecisionInput) => Decision
  refresh: () => void
}

const DocumentsContext = createContext<DocumentsContextValue | null>(null)

export function DocumentsProvider({ children }: { children: ReactNode }) {
  const [decisions, setDecisions] = useState<Decision[]>(() => loadDecisions())
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const refresh = useCallback(() => {
    setDecisions(loadDecisions())
  }, [])

  const createDecision = useCallback((input: CreateDecisionInput) => {
    const decision: Decision = {
      id: crypto.randomUUID(),
      title: input.title.trim(),
      meta: input.meta.trim(),
      category: input.category,
      contentHtml: input.contentHtml,
      fileName: input.fileName,
      createdAt: new Date().toISOString(),
      createdBy: input.createdBy,
    }
    addDecision(decision)
    setDecisions(loadDecisions())
    return decision
  }, [])

  const value = useMemo(
    () => ({
      decisions,
      selectedId,
      selectDecision: setSelectedId,
      clearSelection: () => setSelectedId(null),
      createDecision,
      refresh,
    }),
    [decisions, selectedId, createDecision, refresh],
  )

  return <DocumentsContext.Provider value={value}>{children}</DocumentsContext.Provider>
}

export function useDocuments(): DocumentsContextValue {
  const ctx = useContext(DocumentsContext)
  if (!ctx) throw new Error('useDocuments must be used within DocumentsProvider')
  return ctx
}
