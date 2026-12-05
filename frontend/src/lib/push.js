import { api } from '../api/client'

// Browser push for dose reminders and alerts. The server sends them (Supabase cron -> /api/cron/reminders).

export const pushSupported = () =>
    typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

const keyBytes = (base64url) => {
    const raw = atob(base64url.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (base64url.length % 4)) % 4))
    return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}

/** 'on' | 'off' | 'blocked' | 'unsupported' */
export async function pushStatus() {
    if (!pushSupported()) return 'unsupported'
    if (Notification.permission === 'denied') return 'blocked'
    const registration = await navigator.serviceWorker.getRegistration()
    const subscription = await registration?.pushManager.getSubscription()
    return subscription && Notification.permission === 'granted' ? 'on' : 'off'
}

/** Ask permission, subscribe this device and tell the server. Throws an Error with a message to show. */
export async function enableReminders() {
    if (!pushSupported()) throw new Error('This browser cannot show reminders. Try Chrome on Android, or add AgeWell to your home screen.')
    const permission = await Notification.requestPermission()
    if (permission !== 'granted') throw new Error('Notifications are blocked. Allow them for AgeWell in your browser settings.')

    const key = await api.getPushKey()
    if (!key?.enabled || !key.public_key) throw new Error('Reminders are not set up on the server yet.')

    const registration = (await navigator.serviceWorker.getRegistration()) || (await navigator.serviceWorker.register('/sw.js'))
    await navigator.serviceWorker.ready
    const subscription = (await registration.pushManager.getSubscription())
        || (await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key.public_key) }))

    const saved = await api.savePushSubscription(subscription.toJSON())
    if (!saved?.success) throw new Error(saved?.error || 'Could not turn on reminders. Please try again.')
}
