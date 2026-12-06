import { useCallback, useEffect, useState } from 'react'
import { Plus, X } from 'lucide-react'
import { api } from '../api/client'
import { useAuth } from '../contexts/AuthContext'
import { ElderPage, Split, Loading, ErrorNote } from '../components/ElderNav'
import FamilyPage, { Notice, NotLinked, lone } from '../components/family/FamilyPage'
import { useT, translate } from '../lib/i18n'

const SLOTS = [
  { time: '08:00', label: 'Morning' },
  { time: '14:00', label: 'Afternoon' },
  { time: '18:00', label: 'Evening' },
  { time: '21:00', label: 'Night' },
]
const FOOD = ['Before food', 'After food']

/** Type a medicine in, or stop one. Elders manage their own; caregivers their linked elder's (RLS enforces both). */
export default function ManageMedicines() {
  const { activeRole, user, linkedElderId } = useAuth()
  const { t } = useT()
  const isCaregiver = activeRole === 'caregiver' // profiles.role is legacy and null for newer accounts
  const elderId = isCaregiver ? linkedElderId : user?.id
  const tr = isCaregiver ? (s, v) => translate(s, v, 'en') : t

  const [meds, setMeds] = useState(null)
  const [error, setError] = useState('')
  const [name, setName] = useState('')
  const [dose, setDose] = useState('')
  const [times, setTimes] = useState(['08:00'])
  const [custom, setCustom] = useState('')
  const [food, setFood] = useState('')
  const [pills, setPills] = useState('')
  const [saving, setSaving] = useState(false)
  const [savedName, setSavedName] = useState('')

  const load = useCallback(async () => {
    if (!elderId) return
    setError('')
    const result = await api.getMedications(elderId)
    if (result.success) setMeds(result.medications.filter((m) => m.active !== false))
    else setError('load')
  }, [elderId])

  useEffect(() => { load() }, [load])

  const toggle = (time) => setTimes((list) => (list.includes(time) ? list.filter((x) => x !== time) : [...list, time].sort()))

  const addCustom = () => {
    if (/^\d{2}:\d{2}$/.test(custom) && !times.includes(custom)) setTimes((list) => [...list, custom].sort())
    setCustom('')
  }

  const save = async (e) => {
    e.preventDefault()
    if (!name.trim() || times.length === 0) return
    setSaving(true)
    setError('')
    setSavedName('')
    const result = await api.addMedication({
      user_id: elderId, name: name.trim(), dosage: dose.trim() || null, dosage_unit: '',
      schedule_times: times, special_instructions: food || null,
      pills_remaining: pills === '' ? null : Number(pills),
    })
    setSaving(false)
    if (!result.success) return setError('save')
    setSavedName(name.trim())
    setName('')
    setDose('')
    setTimes(['08:00'])
    setFood('')
    setPills('')
    load()
  }

  const stop = async (med) => {
    if (!window.confirm(tr('Stop {name}? It will no longer be reminded.', { name: med.name }))) return
    const result = await api.updateMedication(med.id, { is_active: false })
    if (result.success) setMeds((list) => list.filter((m) => m.id !== med.id))
    else setError('stop')
  }

  const slotLabel = (time) => tr(SLOTS.find((s) => s.time === time)?.label || time)
  const chip = (on) => `inline-flex min-h-12 items-center gap-2 rounded-full border px-4 text-lg ${on ? 'border-primary bg-primary text-white' : 'border-line bg-white'}`

  const errorText = {
    load: tr('We could not load the medicines. Check your connection and try again.'),
    save: tr('We could not save that. Please try again.'),
    stop: tr('We could not stop that medicine. Please try again.'),
  }[error]

  const form = (
    <form onSubmit={save} className="space-y-6" aria-label={tr('Add a medicine')}>
      <h2 className="text-2xl">{tr('Add a medicine')}</h2>
      <label className="block">
        <span className="text-lg font-bold">{tr('Medicine name')}</span>
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoComplete="off"
          placeholder={tr('For example: Metformin')} className="input mt-2 w-full text-lg" />
      </label>
      <label className="block">
        <span className="text-lg font-bold">{tr('How much')} <span className="font-normal text-sage-700">({tr('optional')})</span></span>
        <input value={dose} onChange={(e) => setDose(e.target.value)} maxLength={60} autoComplete="off"
          placeholder={tr('For example: 1 tablet or 500 mg')} className="input mt-2 w-full text-lg" />
      </label>
      <fieldset>
        <legend className="text-lg font-bold">{tr('When to take it')}</legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {SLOTS.map((s) => (
            <button key={s.time} type="button" aria-pressed={times.includes(s.time)} onClick={() => toggle(s.time)} className={chip(times.includes(s.time))}>
              {tr(s.label)} <span className="opacity-80">{s.time}</span>
            </button>
          ))}
          {times.filter((x) => !SLOTS.some((s) => s.time === x)).map((x) => (
            <button key={x} type="button" onClick={() => toggle(x)} className={chip(true)} aria-label={tr('Remove {time}', { time: x })}>
              {x} <X className="h-4 w-4" aria-hidden="true" />
            </button>
          ))}
        </div>
        <div className="mt-3 flex items-center gap-2">
          <label className="sr-only" htmlFor="custom-time">{tr('Another time')}</label>
          <input id="custom-time" type="time" value={custom} onChange={(e) => setCustom(e.target.value)} className="input w-40 text-lg" />
          <button type="button" onClick={addCustom} disabled={!custom} className="btn-secondary min-h-12">{tr('Add time')}</button>
        </div>
        {times.length === 0 && <p className="mt-2 text-lg text-rose-700">{tr('Choose at least one time.')}</p>}
      </fieldset>
      <label className="block">
        <span className="text-lg font-bold">{tr('Pills left')} <span className="font-normal text-sage-700">({tr('optional')})</span></span>
        <input type="number" inputMode="numeric" min="0" max="9999" value={pills} onChange={(e) => setPills(e.target.value)}
          className="input mt-2 w-40 text-lg" aria-describedby="pills-hint" />
        <span id="pills-hint" className="mt-1 block text-lg text-sage-700">{tr('We remind you to refill when less than 3 days are left.')}</span>
      </label>
      <fieldset>
        <legend className="text-lg font-bold">{tr('With food?')} <span className="font-normal text-sage-700">({tr('optional')})</span></legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {FOOD.map((f) => (
            <button key={f} type="button" aria-pressed={food === f} onClick={() => setFood(food === f ? '' : f)} className={chip(food === f)}>{tr(f)}</button>
          ))}
        </div>
      </fieldset>
      <button type="submit" disabled={saving || !name.trim() || times.length === 0} className={`btn-primary text-xl ${lone}`}>
        <Plus strokeWidth={1.75} aria-hidden="true" /> {saving ? tr('Saving...') : tr('Save medicine')}
      </button>
      {savedName && <p role="status" className="text-lg font-bold text-emerald-800">{tr('{name} is saved. Reminders start at its next time.', { name: savedName })}</p>}
    </form>
  )

  const list = meds === null ? (error ? null : <Loading label={tr('Loading...')} />) : (
    <section aria-label={tr('Current medicines')}>
      <h2 className="text-2xl">{tr('Current medicines')}</h2>
      {meds.length === 0 ? (
        <p className="mt-2 text-lg text-sage-700">{tr('No medicines yet.')}</p>
      ) : (
        <ul className="mt-2 divide-y divide-line">
          {meds.map((m) => (
            <li key={m.id} className="flex items-start gap-3 py-4">
              <div className="min-w-0 flex-1">
                <p className="break-words text-xl font-bold">{m.name}</p>
                <p className="mt-1 text-lg text-sage-700">
                  {[m.dosage, m.schedule_times.map(slotLabel).join(', '), m.special_instructions && tr(m.special_instructions), m.pills_remaining != null && tr('{n} left', { n: m.pills_remaining })].filter(Boolean).join(' · ')}
                </p>
              </div>
              <button type="button" onClick={() => stop(m)} className="btn-secondary min-h-12 shrink-0" aria-label={tr('Stop {name}', { name: m.name })}>
                {tr('Stop medicine')}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )

  if (isCaregiver) {
    if (!elderId) return <FamilyPage title="Add or stop medicines" back="/family/meds"><NotLinked /></FamilyPage>
    return (
      <FamilyPage title="Add or stop medicines" sub="Type a medicine in, or stop one that is no longer taken." back="/family/meds" aside={list}>
        {errorText && <Notice onRetry={error === 'load' ? load : undefined}>{errorText}</Notice>}
        {form}
      </FamilyPage>
    )
  }

  return (
    <ElderPage title={t('Add or stop medicines')} backTo="/elder/meds" art="pills">
      <Split aside={list}>
        {errorText && <ErrorNote onRetry={error === 'load' ? load : undefined}>{errorText}</ErrorNote>}
        {form}
      </Split>
    </ElderPage>
  )
}
