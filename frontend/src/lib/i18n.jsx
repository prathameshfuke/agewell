import { useSyncExternalStore } from 'react'

// Hindi for the elder screens. Keys are the English text, so a missing entry just shows English.
// ponytail: one flat dictionary, move to i18next when a third language or real plurals arrive.
const HI = {
  // navigation and shared shell
  Home: 'होम', Meds: 'दवाइयाँ', Symptoms: 'लक्षण', Health: 'सेहत', Emergency: 'आपातकाल', Profile: 'प्रोफ़ाइल',
  'Go back': 'वापस जाएँ', Back: 'वापस', 'Loading...': 'लोड हो रहा है...', 'Try again': 'फिर से कोशिश करें',

  // dashboard
  Hello: 'नमस्ते', 'Hello, {name}': 'नमस्ते, {name}', Notifications: 'सूचनाएँ',
  'Notifications, {n} unread': 'सूचनाएँ, {n} नई',
  'Checking your medicines...': 'आपकी दवाइयाँ देख रहे हैं...',
  'This is taking longer than usual. Check your connection and try again.': 'इसमें सामान्य से ज़्यादा समय लग रहा है। इंटरनेट देखकर फिर कोशिश करें।',
  'We could not load your medicines. Check your connection and try again.': 'आपकी दवाइयाँ लोड नहीं हो सकीं। इंटरनेट देखकर फिर कोशिश करें।',
  'Next medicine': 'अगली दवा', Medicine: 'दवा', '{dose} at {time}': '{time} बजे, {dose}',
  'Time to take it now': 'अभी लेने का समय है', 'In {h} h {m} min': '{h} घंटे {m} मिनट में', 'In {m} min': '{m} मिनट में',
  'Take now': 'अभी ले ली', 'I am not sure': 'मुझे पक्का नहीं पता', 'Skip this one': 'यह छोड़ दें',
  'All done for today': 'आज की सब दवाइयाँ हो गईं',
  'You took {done} of {total} medicines.': 'आपने {total} में से {done} दवाइयाँ लीं।',
  'You took {done} of {total} medicines, and skipped {missed}.': 'आपने {total} में से {done} दवाइयाँ लीं, और {missed} छोड़ीं।',
  'No medicines today': 'आज कोई दवा नहीं',
  'Nothing is scheduled. Add your medicines to get reminders.': 'कुछ तय नहीं है। याद दिलाने के लिए अपनी दवाइयाँ जोड़ें।',
  'See my medicines': 'मेरी दवाइयाँ देखें', 'My medicines': 'मेरी दवाइयाँ', 'How I feel': 'मेरी तबीयत',
  'Call family': 'परिवार को फ़ोन करें', 'Add a number first': 'पहले नंबर जोड़ें', 'Main actions': 'मुख्य काम',
  'My health': 'मेरी सेहत', 'Connected. Waiting for readings.': 'जुड़ा है। रीडिंग का इंतज़ार है।',
  'Device not connected': 'डिवाइस जुड़ा नहीं है',
  'Heart rate {n} bpm': 'धड़कन {n} bpm', 'Oxygen {n}%': 'ऑक्सीजन {n}%',
  'How do you feel?': 'आपकी तबीयत कैसी है?', Close: 'बंद करें', Good: 'अच्छी', Okay: 'ठीक', 'Not well': 'ठीक नहीं',
  'Check my symptoms': 'मेरे लक्षण जाँचें', 'Close notifications': 'सूचनाएँ बंद करें',
  'You have no notifications.': 'कोई सूचना नहीं है।',
  'We could not find this dose. Please pull to refresh and try again.': 'यह खुराक नहीं मिली। पेज रीफ़्रेश करके फिर कोशिश करें।',
  'We could not save that. Check your connection and press the button again.': 'सेव नहीं हो सका। इंटरनेट देखकर बटन फिर दबाएँ।',
  'We could not save that. Please try again.': 'सेव नहीं हो सका। फिर कोशिश करें।',
  'We could not tell your caregiver. Please call them instead.': 'देखभाल करने वाले को नहीं बता सके। कृपया उन्हें फ़ोन करें।',
  'Your caregiver has been told. Wait before taking it.': 'देखभाल करने वाले को बता दिया गया है। लेने से पहले रुकें।',
  'We could not save how you feel. Please try again.': 'आपकी तबीयत सेव नहीं हो सकी। फिर कोशिश करें।',
  'Saved. If you feel worse, use Emergency.': 'सेव हो गया। तबीयत बिगड़े तो आपातकाल बटन दबाएँ।',
  'Saved. Thank you.': 'सेव हो गया। धन्यवाद।',

  // reminders card
  'Turn on reminders': 'रिमाइंडर चालू करें', 'Turning on...': 'चालू हो रहा है...',
  'Get a notification on this phone when it is time for a medicine, even when AgeWell is closed.':
    'दवा का समय होने पर इस फ़ोन पर सूचना पाएँ, चाहे AgeWell बंद हो।',
  'Notifications are blocked. Allow them for AgeWell in your browser settings, then reload.':
    'सूचनाएँ बंद हैं। ब्राउज़र की सेटिंग में AgeWell के लिए चालू करें, फिर पेज रीफ़्रेश करें।',
  'This browser cannot show reminders. Try Chrome on Android, or add AgeWell to your home screen.':
    'यह ब्राउज़र रिमाइंडर नहीं दिखा सकता। Android पर Chrome आज़माएँ, या AgeWell को होम स्क्रीन पर जोड़ें।',

  // emergency
  'Your emergency contact': 'आपका आपातकालीन संपर्क', 'Emergency contact': 'आपातकालीन संपर्क',
  'Call {name}': '{name} को फ़ोन करें', contact: 'संपर्क',
  'You have not added an emergency contact yet.': 'आपने अभी तक कोई आपातकालीन संपर्क नहीं जोड़ा है।',
  'Add a contact in settings': 'सेटिंग में संपर्क जोड़ें',
  'Do you need help right now?': 'क्या आपको अभी मदद चाहिए?', 'I need help': 'मुझे मदद चाहिए',
  'Call {n} directly': 'सीधे {n} पर फ़ोन करें', 'Call {n}': '{n} पर फ़ोन करें',
  'Confirm emergency': 'आपातकाल की पुष्टि करें', 'Send an alert?': 'अलर्ट भेजें?',
  'Your caregivers will get an urgent alert. Then you can call for help.': 'आपके देखभाल करने वालों को तुरंत अलर्ट जाएगा। फिर आप मदद के लिए फ़ोन कर सकते हैं।',
  'Sending...': 'भेज रहे हैं...', 'Yes, send the alert': 'हाँ, अलर्ट भेजें', 'No, I am okay': 'नहीं, मैं ठीक हूँ',
  'The alert did not send.': 'अलर्ट नहीं गया।', 'Your alert is saved.': 'आपका अलर्ट सेव हो गया है।',
  'Your caregivers have been alerted.': 'आपके देखभाल करने वालों को अलर्ट भेज दिया गया है।',
  'Please call now. Check your internet connection.': 'कृपया अभी फ़ोन करें। इंटरनेट देखें।',
  '{n} caregiver(s) will see it in AgeWell.': '{n} देखभाल करने वाले इसे AgeWell में देखेंगे।',
  '{n} caregiver(s) will see it in AgeWell and got a notification.': '{n} देखभाल करने वाले इसे AgeWell में देखेंगे, और उन्हें सूचना मिल गई है।',
  'No caregiver is linked yet, so please call for help.': 'अभी कोई देखभाल करने वाला जुड़ा नहीं है, कृपया मदद के लिए फ़ोन करें।',
  'A text message went to {n} phone number(s).': '{n} फ़ोन नंबर पर SMS भेजा गया।',
  'I am safe now': 'अब मैं सुरक्षित हूँ',
}

const KEY = 'uiLang'
const subs = new Set()
let lang = localStorage.getItem(KEY) || (navigator.language?.startsWith('hi') ? 'hi' : 'en')
document.documentElement.lang = lang

export function setLang(next) {
  lang = next
  localStorage.setItem(KEY, next)
  document.documentElement.lang = next
  subs.forEach((fn) => fn())
}

export function translate(text, vars, l = lang) {
  let out = (l === 'hi' && HI[text]) || text
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.replaceAll(`{${k}}`, String(v))
  return out
}

const subscribe = (fn) => { subs.add(fn); return () => subs.delete(fn) }

/** const { t, lang } = useT(); t('Hello, {name}', { name }) */
export function useT() {
  const l = useSyncExternalStore(subscribe, () => lang)
  return { lang: l, t: (text, vars) => translate(text, vars, l) }
}

/** Small हिंदी / English switch. */
export function LangSwitch({ className = '' }) {
  const { lang: l } = useT()
  return (
    <div role="group" aria-label="Language / भाषा" className={`inline-flex rounded-full border border-line bg-white p-1 ${className}`}>
      {[['hi', 'हिंदी'], ['en', 'English']].map(([code, label]) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={l === code}
          onClick={() => setLang(code)}
          className={`min-h-10 rounded-full px-3 text-base ${l === code ? 'bg-primary text-white' : 'text-sage-700'}`}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
