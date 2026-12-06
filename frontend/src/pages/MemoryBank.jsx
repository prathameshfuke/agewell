import { useCallback, useEffect, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { api } from '../api/client'
import { useAuth } from '../contexts/AuthContext'
import { ElderPage, Split, Loading, ErrorNote, EmptyNote } from '../components/ElderNav'
import FamilyPage, { Notice, NotLinked, lone } from '../components/family/FamilyPage'
import { useT } from '../lib/i18n'

export const MEMORY_CATEGORIES = [
  { key: 'person', label: 'People' },
  { key: 'place', label: 'Where things are' },
  { key: 'routine', label: 'Routines' },
  { key: 'health', label: 'Health' },
  { key: 'story', label: 'Stories' },
  { key: 'note', label: 'Other' },
]
const EXAMPLES = {
  person: 'Rohan is my grandson. He lives in Pune.',
  place: 'The spare house key is in the top kitchen drawer.',
  routine: 'I walk in the park every evening at 6.',
  health: 'Dr. Mehta is my heart doctor.',
  story: 'We got married in Nashik in 1975.',
  note: 'The milkman comes at 7 every morning.',
}

/** The elder's memory bank. Elders and their linked caregivers read and add to the same list. */
export default function MemoryBank() {
  const { user, activeRole, linkedElderId } = useAuth()
  const { t } = useT()
  const isCaregiver = activeRole === 'caregiver' // profiles.role is legacy and null for newer accounts
  const elderId = isCaregiver ? linkedElderId : user?.id
  const tr = isCaregiver ? (s) => s : t // caregiver screens stay English

  const [memories, setMemories] = useState(null)
  const [error, setError] = useState('')
  const [category, setCategory] = useState('person')
  const [content, setContent] = useState('')
  const [saving, setSaving] = useState(false)
  const [filter, setFilter] = useState('all')

  const load = useCallback(async () => {
    if (!elderId) return
    setError('')
    const result = await api.listMemories(elderId)
    if (result.success) setMemories(result.memories)
    else setError('load')
  }, [elderId])

  useEffect(() => { load() }, [load])

  const add = async (e) => {
    e.preventDefault()
    if (!content.trim()) return
    setSaving(true)
    setError('')
    const result = await api.addMemory(elderId, user.id, category, content)
    setSaving(false)
    if (!result.success) return setError('save')
    setMemories((list) => [result.memory, ...(list || [])])
    setContent('')
  }

  const remove = async (memory) => {
    if (!window.confirm(tr('Delete this memory?'))) return
    const result = await api.deleteMemory(memory.id)
    if (result.success) setMemories((list) => list.filter((m) => m.id !== memory.id))
    else setError('delete')
  }

  const errorText = {
    load: tr('We could not load the memories. Check your connection and try again.'),
    save: tr('We could not save that. Please try again.'),
    delete: tr('We could not delete that. Please try again.'),
  }[error]

  const shown = (memories || []).filter((m) => filter === 'all' || m.category === filter)
  const labelOf = (key) => tr(MEMORY_CATEGORIES.find((c) => c.key === key)?.label || 'Other')

  const form = (
    <form onSubmit={add} className="space-y-4" aria-label={tr('Add a memory')}>
      <h2 className="text-2xl">{tr('Add a memory')}</h2>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={tr('Kind of memory')}>
        {MEMORY_CATEGORIES.map((c) => (
          <button key={c.key} type="button" role="radio" aria-checked={category === c.key} onClick={() => setCategory(c.key)}
            className={`min-h-11 rounded-full border px-4 text-base ${category === c.key ? 'border-primary bg-primary text-white' : 'border-line bg-white'}`}>
            {tr(c.label)}
          </button>
        ))}
      </div>
      <label className="block">
        <span className="sr-only">{tr('Memory')}</span>
        <textarea value={content} onChange={(e) => setContent(e.target.value)} maxLength={1000} rows={3}
          placeholder={`${tr('For example:')} ${tr(EXAMPLES[category])}`} className="input min-h-[96px] w-full text-lg" />
      </label>
      <button type="submit" disabled={saving || !content.trim()} className={`btn-primary ${lone}`}>
        <Plus strokeWidth={1.75} aria-hidden="true" /> {saving ? tr('Saving...') : tr('Save memory')}
      </button>
      {!isCaregiver && <p className="text-base text-sage-600">{tr('Tip: you can also tell the voice assistant "remember that ..."')}</p>}
    </form>
  )

  const list = memories === null ? (
    error ? null : <Loading label={tr('Loading...')} />
  ) : memories.length === 0 ? (
    <EmptyNote title={tr('No memories yet')} art="together">
      {tr('Save names, places and routines here. The voice assistant uses them to answer questions.')}
    </EmptyNote>
  ) : (
    <section aria-label={tr('Saved memories')}>
      <div className="mb-4 flex flex-wrap gap-2">
        {[{ key: 'all', label: 'All' }, ...MEMORY_CATEGORIES].map((c) => (
          <button key={c.key} type="button" aria-pressed={filter === c.key} onClick={() => setFilter(c.key)}
            className={`min-h-11 rounded-full px-3 text-base ${filter === c.key ? 'bg-primary-bg font-bold text-primary' : 'text-sage-700 hover:bg-paper-2'}`}>
            {tr(c.label)}
          </button>
        ))}
      </div>
      <ul className="divide-y divide-line">
        {shown.map((m) => (
          <li key={m.id} className="flex items-start gap-3 py-4">
            <div className="min-w-0 flex-1">
              <p className="break-words text-xl">{m.content}</p>
              <p className="mt-1 text-base text-sage-600">
                {labelOf(m.category)}
                {m.source === 'assistant' ? ` · ${tr('saved by the voice assistant')}` : ''}
                {m.created_by && m.created_by !== elderId ? ` · ${tr('added by family')}` : ''}
              </p>
            </div>
            <button type="button" onClick={() => remove(m)} aria-label={`${tr('Delete')}: ${m.content.slice(0, 40)}`}
              className="btn-icon-ghost shrink-0">
              <Trash2 className="h-5 w-5" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  )

  if (isCaregiver) {
    if (!elderId) return <FamilyPage title="Memory bank" back><NotLinked /></FamilyPage>
    return (
      <FamilyPage title="Memory bank" sub="Names, places and routines the voice assistant uses to help them remember." back aside={form}>
        {errorText && <Notice onRetry={error === 'load' ? load : undefined}>{errorText}</Notice>}
        {list}
      </FamilyPage>
    )
  }

  return (
    <ElderPage title={t('Memory bank')} subtitle={t('Things to remember, kept safe in one place.')} art="together">
      <Split aside={form}>
        {errorText && <ErrorNote onRetry={error === 'load' ? load : undefined}>{errorText}</ErrorNote>}
        {list}
      </Split>
    </ElderPage>
  )
}
