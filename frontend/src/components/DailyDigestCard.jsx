import { useEffect, useState } from 'react'
import { ClipboardList } from 'lucide-react'
import { api } from '../api/client'
import { useAuth } from '../contexts/AuthContext'

// Today's summary for a linked elder: medicines, alerts, check-ins. Caregiver view only.
export default function DailyDigestCard({ elderId }) {
    const { activeRole } = useAuth()
    const [digest, setDigest] = useState(null)
    const isCaregiver = activeRole === 'caregiver'

    useEffect(() => {
        if (!isCaregiver || !elderId) return undefined
        let alive = true
        api.getDailyDigest(elderId).then((d) => alive && d?.medicines && setDigest(d))
        return () => { alive = false }
    }, [elderId, isCaregiver])

    if (!isCaregiver || !digest) return null
    const { medicines: m, alerts: a, checkins: c } = digest
    return (
        <section className="band" aria-labelledby="digest-title">
            <h2 id="digest-title" className="flex items-center gap-2 text-2xl">
                <ClipboardList strokeWidth={1.75} aria-hidden="true" /> Daily digest
            </h2>
            <ul className="mt-3 space-y-1 text-lg">
                <li>Medicines: {m.taken} taken, {m.missed} missed{m.pending ? `, ${m.pending} still due` : ''}</li>
                <li>Alerts: {a.count ? `${a.count} raised${a.critical ? ` (${a.critical} serious)` : ''}${a.urgent_symptom_checks ? `, ${a.urgent_symptom_checks} urgent symptom check` : ''}` : 'none'}</li>
                <li>Check-ins: {c.count ? `${c.count}${c.unwell ? ` (${c.unwell} felt unwell)` : ''}` : 'none yet'}</li>
            </ul>
        </section>
    )
}
