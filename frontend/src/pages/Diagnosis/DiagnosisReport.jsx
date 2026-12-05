import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { AlertTriangle, ArrowLeft, CheckCircle, Download, Loader2, Share2 } from 'lucide-react'

import { api } from '../../api/client'
import { useAuth } from '../../contexts/AuthContext'
import ElderNav from '../../components/ElderNav'
import FamilyNav from '../../components/FamilyNav'
import { notify } from '../../lib/notify'
import { Card, Button } from '../../components/ui'
import { PageLayout, PageHeader, PageMain, PageSection } from '../../components/layout'

const urgencyClasses = {
    ROUTINE: 'bg-emerald-100 text-emerald-700 border-emerald-200',
    CONSULT_SOON: 'bg-amber-100 text-amber-800 border-amber-200',
    GO_NOW: 'bg-rose-100 text-rose-700 border-rose-200'
}

const DISCLAIMER = 'This summary is for informational purposes only and is not a medical diagnosis. Consult a qualified doctor.'

export default function DiagnosisReport() {
    const navigate = useNavigate()
    const location = useLocation()
    const { user, profile, activeRole, linkedElderId } = useAuth()

    const [sharing, setSharing] = useState(false)
    const [shareMessage, setShareMessage] = useState('')
    const [dismissed, setDismissed] = useState(false)

    const querySessionId = useMemo(() => {
        const params = new URLSearchParams(location.search)
        return params.get('session_id') || ''
    }, [location.search])

    const sessionId = location.state?.session_id || querySessionId
    const reportStorageKey = sessionId ? `agewell_diag_report_${sessionId}` : null
    const [hydrating, setHydrating] = useState(false)

    const [reportState, setReportState] = useState(() => {
        if (location.state?.report) {
            return {
                report: location.state.report,
                session_id: sessionId,
                urgency_level: location.state?.urgency_level,
                alert_sent: location.state?.alert_sent,
                alert_channels: location.state?.alert_channels || [],
                patient_name: location.state?.patient_name,
            }
        }

        if (!reportStorageKey) return null

        try {
            const raw = sessionStorage.getItem(reportStorageKey)
            return raw ? JSON.parse(raw) : null
        } catch {
            return null
        }
    })

    const report = reportState?.report || null
    const urgencyLevel = reportState?.urgency_level || report?.urgency_level || 'ROUTINE'
    const urgencyReason = report?.urgency_reason || 'Please seek medical attention.'
    const alertSent = Boolean(reportState?.alert_sent)
    const alertChannels = Array.isArray(reportState?.alert_channels)
        ? reportState.alert_channels
        : []

    const patientName = useMemo(() => {
        return reportState?.patient_name || location.state?.patient_name || profile?.full_name || user?.user_metadata?.full_name || 'Patient'
    }, [location.state, profile, reportState?.patient_name, user])

    const patientId = useMemo(() => {
        if (activeRole === 'caregiver') return linkedElderId
        return user?.id
    }, [activeRole, profile, user])

    useEffect(() => {
        if (!reportStorageKey || !reportState) return
        try {
            sessionStorage.setItem(reportStorageKey, JSON.stringify(reportState))
        } catch {
            // Ignore storage failures.
        }
    }, [reportState, reportStorageKey])

    useEffect(() => {
        const hydrateReport = async () => {
            if (report || !sessionId || !patientId) return
            setHydrating(true)

            const response = await api.getDiagnosisHistory(patientId)
            if (response?.success) {
                const row = (response.history || []).find((item) => item.session_id === sessionId)
                if (row?.report_json) {
                    setReportState({
                        report: row.report_json,
                        session_id: sessionId,
                        urgency_level: row.urgency_level,
                        alert_sent: row.alert_sent,
                        alert_channels: row.alert_channels || [],
                        patient_name: patientName,
                    })
                }
            }

            setHydrating(false)
        }

        void hydrateReport()
    }, [patientId, patientName, report, sessionId])

    const goBack = () => {
        navigate('/diagnosis/history')
    }

    const handleDownloadPdf = async () => {
        if (!sessionId) return
        const result = await api.downloadDiagnosisPdf(sessionId, patientName)
        if (!result.success) notify(result.error, { error: true })
    }

    const handleShare = async () => {
        if (!sessionId) return
        setSharing(true)
        setShareMessage('')

        const res = await api.shareDiagnosisReport(sessionId, patientName)
        setSharing(false)

        if (res.success) {
            const n = res.caregivers_notified || 0
            setShareMessage(n
                ? `Shared with ${n} caregiver${n === 1 ? '' : 's'}. They will see it on their dashboard.`
                : 'No caregiver is linked yet. Share a pairing code to add one.')
        } else {
            setShareMessage(res.error || 'Could not share report.')
        }
    }

    if (!report) {
        return (
            <PageLayout
                header={
                    <PageHeader>
                        <div className="flex items-center gap-3">
                            <motion.button
                                whileTap={{ scale: 0.95 }}
                                onClick={goBack}
                                className="btn-icon-ghost"
                                aria-label="Back to history"
                            >
                                <ArrowLeft className="w-6 h-6" />
                            </motion.button>
                            <h1 className="text-2xl font-serif text-sage-900">Your report</h1>
                        </div>
                    </PageHeader>
                }
                nav={activeRole === 'caregiver' ? <FamilyNav /> : <ElderNav onImOk={() => { }} />}
            >
                <PageMain>
                    <Card>
                        {hydrating ? (
                            <div className="flex items-center gap-2 text-sage-600">
                                <Loader2 className="w-5 h-5 animate-spin" />
                                <p className="text-sage-700 text-lg">Restoring report...</p>
                            </div>
                        ) : (
                            <p className="text-sage-700 text-lg">No report found. Open a session from history or complete a new symptom check.</p>
                        )}
                        <Button className="mt-4" onClick={() => navigate('/diagnosis/history')}>Go to History</Button>
                    </Card>
                </PageMain>
            </PageLayout>
        )
    }

    return (
        <PageLayout
            header={
                <PageHeader>
                    <div className="flex items-start gap-3">
                        <motion.button
                            whileTap={{ scale: 0.95 }}
                            onClick={goBack}
                            className="btn-icon-ghost"
                            aria-label="Back to history"
                        >
                            <ArrowLeft className="w-6 h-6" />
                        </motion.button>
                        <div>
                            <h1 className="text-3xl font-serif text-sage-900">Your symptom summary</h1>
                            <p className="text-sage-500 text-lg mt-1">Prepared for doctor discussion.</p>
                        </div>
                    </div>
                </PageHeader>
            }
            nav={activeRole === 'caregiver' ? <FamilyNav /> : <ElderNav onImOk={() => { }} />}
            
        >
            <PageMain>
                {urgencyLevel === 'GO_NOW' && !dismissed && (
                    <div className="fixed inset-0 bg-rose-600 z-50 flex flex-col items-center justify-center p-8 text-white">
                        <AlertTriangle size={64} className="mb-4 animate-pulse" />
                        <h1 className="text-3xl font-bold text-center mb-3">Get help now</h1>
                        <p className="text-xl text-center text-rose-100 mb-8">{urgencyReason}</p>
                        <p className="text-base text-rose-100 mb-8 text-center">
                            {alertSent
                                ? 'Your family has been notified automatically.'
                                : 'Please contact a caregiver and emergency services now.'}
                        </p>
                        <div className="flex flex-col gap-3 w-full max-w-xs">
                            <a
                                href="tel:112"
                                className="bg-white text-rose-600 font-bold text-lg py-4 px-8 rounded-xl text-center"
                            >
                                Call Emergency (112)
                            </a>
                            <button
                                onClick={() => setDismissed(true)}
                                className="bg-rose-700 text-white font-medium py-3 px-8 rounded-xl"
                            >
                                View Full Report
                            </button>
                        </div>
                    </div>
                )}

                <PageSection>
                    <Card>
                        <div className="flex items-center justify-between gap-3 mb-3">
                            <div className="text-xl font-bold text-sage-800">Urgency</div>
                            <span className={`px-3 py-1.5 rounded-xl border font-bold ${urgencyClasses[urgencyLevel] || urgencyClasses.ROUTINE}`}>
                                {urgencyLevel}
                            </span>
                        </div>
                        <p className="text-sage-700 text-lg">{urgencyReason}</p>

                        {alertSent && (
                            <div className="mt-4 p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-start gap-3">
                                <CheckCircle className="text-emerald-600 mt-0.5 shrink-0" size={20} />
                                <div>
                                    <p className="font-semibold text-emerald-800 text-base">Family notified</p>
                                    <p className="text-emerald-800 text-base mt-0.5">
                                        Alert sent via {(alertChannels.length > 0 ? alertChannels.join(', ') : 'in_app')} to your registered contacts.
                                    </p>
                                </div>
                            </div>
                        )}
                    </Card>
                </PageSection>

                <PageSection delay={0.05}>
                    <Card>
                        <h2 className="text-2xl font-bold text-sage-900 mb-2">Summary</h2>
                        <p className="text-sage-700 text-lg leading-relaxed">{report.symptom_summary}</p>
                    </Card>
                </PageSection>

                <PageSection delay={0.1}>
                    <Card>
                        <h2 className="text-2xl font-bold text-sage-900 mb-2">Possible conditions</h2>
                        <ul className="space-y-2 text-lg text-sage-700">
                            {(report.possible_conditions || []).map((condition, idx) => (
                                <li key={`${condition}-${idx}`}>- {condition}</li>
                            ))}
                        </ul>
                    </Card>
                </PageSection>

                <PageSection delay={0.15}>
                    <Card>
                        <h2 className="text-2xl font-bold text-sage-900 mb-2">Medicine flags</h2>
                        {(report.medication_flags || []).length > 0 ? (
                            <ul className="space-y-2 text-lg text-sage-700">
                                {report.medication_flags.map((flag, idx) => (
                                    <li key={`${flag}-${idx}`}>- {flag}</li>
                                ))}
                            </ul>
                        ) : (
                            <p className="text-sage-500 text-lg">No medication side-effect flags found from this intake.</p>
                        )}
                    </Card>
                </PageSection>

                <PageSection delay={0.2}>
                    <Card>
                        <h2 className="text-2xl font-bold text-sage-900 mb-2">Questions to Ask Your Doctor</h2>
                        <ul className="space-y-2 text-lg text-sage-700">
                            {(report.doctor_questions || []).map((question, idx) => (
                                <li key={`${question}-${idx}`}>- {question}</li>
                            ))}
                        </ul>
                    </Card>
                </PageSection>

                <PageSection delay={0.25}>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <Button
                            variant="primary"
                            size="lg"
                            icon={Download}
                            fullWidth
                            onClick={handleDownloadPdf}
                        >
                            Download PDF
                        </Button>
                        <Button
                            variant="secondary"
                            size="lg"
                            icon={Share2}
                            fullWidth
                            onClick={handleShare}
                            loading={sharing}
                        >
                            Share with Caregiver
                        </Button>
                    </div>
                    {shareMessage && (
                        <p className="mt-3 text-center text-sage-600 font-semibold">{shareMessage}</p>
                    )}
                </PageSection>

                <div className="text-base text-sage-600 text-center pb-2">
                    {report.disclaimer || DISCLAIMER}
                </div>
            </PageMain>
        </PageLayout>
    )
}
