import { useEffect, useState } from 'react'
import { BellRing } from 'lucide-react'
import { enableReminders, pushStatus } from '../lib/push'
import { useT } from '../lib/i18n'

// Turns on push reminders for this device. Hidden once they are on.
export default function RemindersCard({ forCaregiver = false }) {
    const [status, setStatus] = useState('loading')
    const [working, setWorking] = useState(false)
    const [error, setError] = useState('')
    const { t } = useT()

    useEffect(() => {
        let alive = true
        pushStatus().then((s) => alive && setStatus(s)).catch(() => alive && setStatus('unsupported'))
        return () => { alive = false }
    }, [])

    if (status === 'loading' || status === 'on') return null

    const turnOn = async () => {
        setWorking(true)
        setError('')
        try {
            await enableReminders()
            setStatus('on')
        } catch (err) {
            setError(err.message)
            setStatus(await pushStatus().catch(() => 'unsupported'))
        } finally {
            setWorking(false)
        }
    }

    return (
        <section className="band" aria-labelledby="reminders-title">
            <h2 id="reminders-title" className="flex items-center gap-2 text-2xl">
                <BellRing strokeWidth={1.75} aria-hidden="true" /> {t('Turn on reminders')}
            </h2>
            <p className="mt-2 text-lg text-ink-2">
                {forCaregiver
                    ? 'Get a notification on this phone when a dose is missed or the emergency button is pressed.'
                    : t('Get a notification on this phone when it is time for a medicine, even when AgeWell is closed.')}
            </p>
            {status === 'blocked' ? (
                <p className="mt-3 text-lg">{t('Notifications are blocked. Allow them for AgeWell in your browser settings, then reload.')}</p>
            ) : status === 'unsupported' ? (
                <p className="mt-3 text-lg">{t('This browser cannot show reminders. Try Chrome on Android, or add AgeWell to your home screen.')}</p>
            ) : (
                <button type="button" onClick={turnOn} disabled={working} className="btn-primary mt-4">
                    {working ? t('Turning on...') : t('Turn on reminders')}
                </button>
            )}
            {error && <p role="alert" className="mt-3 text-lg text-accent">{error}</p>}
        </section>
    )
}
