/** Hindi for the features screens: a draft an AI wrote, awaiting a Hindi reader's review, as hi.ts says. Keys are the English text. */
export const HI_FEATURES: Record<string, string> = {
  // ---- Quick entry, on Today
  'Type what happened': 'जो हुआ, लिखें',
  '“BP 128/82 this morning” or “headache since lunch, took paracetamol”': '“आज सुबह BP 128/82” या “दोपहर से सिरदर्द, पैरासिटामोल ली”',
  'Read it': 'पढ़ें',
  'Nothing is added until you tick it.': 'जब तक आप टिक न करें, कुछ नहीं जुड़ता।',
  'What it was read as': 'इसे ऐसे पढ़ा गया',
  'Add: {what}': 'जोड़ें: {what}',
  '{what}: value': '{what}: मान',
  '{what}: lower value': '{what}: नीचे वाला मान',
  'Words for this note': 'इस नोट के शब्द',
  'When: {what}': 'कब: {what}',
  'Add ticked': 'टिक किए हुए जोड़ें',
  'Start again': 'फिर से शुरू करें',
  'Picked out without the AI. Check each one.': 'AI के बिना निकाला गया। हर एक जाँच लें।',
  '1 entry added': '1 एंट्री जोड़ी गई',
  '{n} entries added': '{n} एंट्री जोड़ी गईं',
  '{n} added; the rest weren’t: {error}': '{n} जोड़ी गईं; बाकी नहीं जुड़ीं: {error}',
  '{name} taken ({slot})': '{name} ली ({slot})',
  Note: 'नोट',
  Pulse: 'नब्ज़',
  'Home glucose': 'घर पर शुगर',
  Temperature: 'तापमान',
  'Oxygen (SpO₂)': 'ऑक्सीजन (SpO₂)',
  'Body fat': 'शरीर की चर्बी',
  Waist: 'कमर',
  Height: 'लंबाई',
  Sleep: 'नींद',
  Steps: 'कदम',
  'Nothing to add was found in that.': 'इसमें जोड़ने लायक कुछ नहीं मिला।',
  'Your AI is outside your network, so what you type isn’t sent to it. Readings are still picked out.':
    'आपका AI आपके नेटवर्क से बाहर है, इसलिए आप जो लिखते हैं वह उसे नहीं भेजा जाता। रीडिंग फिर भी निकाली जाती हैं।',
  'The AI couldn’t be reached just now. Readings are still picked out.': 'अभी AI से संपर्क नहीं हो सका। रीडिंग फिर भी निकाली जाती हैं।',
  '{name} taken': '{name} ली',
  'Compare two readings': 'दो रीडिंग की तुलना करें',

  // ---- Two readings against each other, on Compare
  'Against each other': 'एक-दूसरे के सामने',
  'Two readings on one chart, one across and one up, each dot a day they were both measured.':
    'एक ही चार्ट पर दो रीडिंग, एक आड़ी और एक खड़ी; हर बिंदु वह दिन है जब दोनों मापी गईं।',
  'This needs two kinds of reading with at least three values each. Add more and come back.':
    'इसके लिए दो तरह की रीडिंग चाहिए, हर एक के कम से कम तीन मान। और जोड़कर फिर आएँ।',
  Across: 'आड़ा',
  Up: 'खड़ा',
  'Lab tests': 'लैब टेस्ट',
  'Body readings': 'शरीर की रीडिंग',
  'Only {n} pairs: too few to say whether these move together.': 'सिर्फ़ {n} जोड़े: यह कहने के लिए बहुत कम हैं कि ये साथ-साथ बदलते हैं या नहीं।',
  'One of them didn’t change, so there’s nothing to compare.': 'इनमें से एक बदला ही नहीं, इसलिए तुलना करने को कुछ नहीं है।',
  'No clear pattern: they don’t seem to move together.': 'कोई साफ़ पैटर्न नहीं: ये साथ-साथ बदलते नहीं लगते।',
  'When one was higher, the other tended to be higher too.': 'जब एक ज़्यादा था, तो दूसरा भी अक्सर ज़्यादा था।',
  'When one was higher, the other was mostly higher too.': 'जब एक ज़्यादा था, तो दूसरा भी ज़्यादातर ज़्यादा था।',
  'When one was higher, the other tended to be lower.': 'जब एक ज़्यादा था, तो दूसरा अक्सर कम था।',
  'When one was higher, the other was mostly lower.': 'जब एक ज़्यादा था, तो दूसरा ज़्यादातर कम था।',
  '{n} pairs. Spearman’s rank correlation: {rho} (−1 to 1; 0 is no pattern).':
    '{n} जोड़े। स्पीयरमैन रैंक सहसंबंध: {rho} (−1 से 1 तक; 0 मतलब कोई पैटर्न नहीं)।',
  '{n} pairs.': '{n} जोड़े।',
  'A lab test is paired with the nearest reading within {days} days.': 'हर लैब टेस्ट को {days} दिन के भीतर की सबसे पास वाली रीडिंग से जोड़ा गया है।',
  '{y} against {x}, {n} pairs': '{x} के सामने {y}, {n} जोड़े',
  '{x} and {y} on {date}': '{date} को {x} और {y}',
  'The pairs as a table': 'जोड़े तालिका में',
  'Two readings that move together don’t show that one causes the other. Something else can move both, such as a new medicine, an illness or the time of year, and a few unusual days can make a pattern appear or hide one. Talk to a doctor before changing anything because of it.':
    'दो रीडिंग साथ-साथ बदलें, तो इससे यह नहीं पता चलता कि एक की वजह से दूसरी बदली। कोई और चीज़ दोनों को बदल सकती है, जैसे नई दवा, कोई बीमारी या मौसम, और कुछ असामान्य दिन किसी पैटर्न को दिखा या छिपा सकते हैं। इसकी वजह से कुछ भी बदलने से पहले डॉक्टर से बात करें।',
  'Blood pressure, top number': 'ब्लड प्रेशर, ऊपर वाला नंबर',
  'Blood pressure, bottom number': 'ब्लड प्रेशर, नीचे वाला नंबर',
  'Heart rate variability (RMSSD)': 'दिल की धड़कन में बदलाव (RMSSD)',
  'Whoop strain': 'Whoop स्ट्रेन',

  // ---- Lab reports by email, in Settings → Connections
  'Lab reports by email': 'ईमेल से लैब रिपोर्ट',
  'Labs that email their reports can send them to one address, or you can forward them there. TabberHealth reads only mail sent to that address, takes its PDF and picture attachments, and puts each report in Review, as if it had been uploaded. It can only read the mailbox: it can’t send, delete or change anything in it.':
    'जो लैब अपनी रिपोर्ट ईमेल करती हैं, वे उन्हें एक पते पर भेज सकती हैं, या आप उन्हें वहाँ फ़ॉरवर्ड कर सकते हैं। TabberHealth सिर्फ़ उसी पते पर आई मेल पढ़ता है, उसकी PDF और तस्वीरें लेता है, और हर रिपोर्ट को जाँचने के लिए रखता है, जैसे उसे अपलोड किया गया हो। यह मेलबॉक्स को सिर्फ़ पढ़ सकता है: उसमें कुछ भेज, मिटा या बदल नहीं सकता।',
  'Not linked.': 'जुड़ा नहीं।',
  'Read lab reports from a Gmail address': 'Gmail पते से लैब रिपोर्ट पढ़ें',
  'Uses the household’s own app in Google Cloud, with the Gmail API turned on and read-only access (gmail.readonly).':
    'Google Cloud में परिवार का अपना ऐप इस्तेमाल होता है, जिसमें Gmail API चालू हो और सिर्फ़ पढ़ने की अनुमति हो (gmail.readonly)।',
  'Address whose mail is read': 'जिस पते की मेल पढ़ी जाती है',
  'A tagged address keeps the rest of the mailbox out of it, such as you+labs@example.com.': 'टैग वाला पता बाकी मेलबॉक्स को अलग रखता है, जैसे you+labs@example.com।',
  'Reports start with': 'रिपोर्ट पहले किसके पास जाएँ',
  'Each moves to whoever its printed name fits. One that fits nobody waits in Review for someone to say whose it is.':
    'हर रिपोर्ट उसके पास जाती है जिससे उस पर छपा नाम मेल खाता है। जो किसी से मेल न खाए, वह जाँच में रुकी रहती है जब तक कोई न बताए कि किसकी है।',
  'The first person added': 'सबसे पहले जोड़ा गया व्यक्ति',
  'Google app: client ID': 'Google ऐप: client ID',
  'Google app: client secret': 'Google ऐप: client secret',
  'Saved. Type a new one to replace it.': 'सेव है। बदलने के लिए नया लिखें।',
  'Only from these senders (optional)': 'सिर्फ़ इन भेजने वालों से (ज़रूरी नहीं)',
  'Addresses or @domains, separated by commas. Mail from them counts only when Gmail confirms the sender. Empty: from anyone, and each report still waits in Review.':
    'पते या @डोमेन, कॉमा से अलग। इनकी मेल तभी गिनी जाती है जब Gmail भेजने वाले की पुष्टि करे। खाली हो तो किसी से भी, और हर रिपोर्ट फिर भी जाँच में रुकती है।',
  'Lab reports by email turned on': 'ईमेल से लैब रिपोर्ट चालू',
  'Can’t link yet': 'अभी जोड़ नहीं सकते',
  Linked: 'जुड़ा है',
  'Not working': 'काम नहीं कर रहा',
  'Reading mail sent to {address} in {mailbox}, every hour.': '{mailbox} में {address} पर आई मेल हर घंटे पढ़ी जा रही है।',
  'Checking now…': 'अभी जाँच रहे हैं…',
  'Last check, {when}:': 'पिछली जाँच, {when}:',
  'Check now': 'अभी जाँचें',
  'Link again': 'फिर से जोड़ें',
  Unlink: 'हटाएँ',
  'Mailbox unlinked': 'मेलबॉक्स हटा दिया गया',
  'Link the mailbox': 'मेलबॉक्स जोड़ें',
  'Google asks you to sign in as the mailbox, then to allow reading its email. Choose the account the address belongs to.':
    'Google आपसे उस मेलबॉक्स के खाते से साइन इन करने और फिर उसकी ईमेल पढ़ने की अनुमति देने को कहेगा। वही खाता चुनें जिसका यह पता है।',
  'Mailbox linked. Reading its lab mail now.': 'मेलबॉक्स जुड़ गया। अब उसकी लैब मेल पढ़ी जा रही है।',
  'Setting up the Google app': 'Google ऐप सेट करना',
  'In Google Cloud: turn on the Gmail API, add the gmail.readonly scope, and make a Web application client. Add this as its authorised redirect address:':
    'Google Cloud में: Gmail API चालू करें, gmail.readonly scope जोड़ें, और एक Web application client बनाएँ। इसे उसके authorised redirect पते के रूप में जोड़ें:',
  'This server needs its own address set first.': 'पहले इस सर्वर का अपना पता सेट होना चाहिए।',
  'Whoever runs the server lets it reach {hosts}.': 'सर्वर चलाने वाले को इसे {hosts} तक पहुँचने देना होगा।',
  'Publish the app (In production) so the link doesn’t end after a week; Google will say it hasn’t verified it, which is expected for the household’s own app.':
    'ऐप को publish करें (In production) ताकि जुड़ाव एक हफ़्ते बाद खत्म न हो; Google कहेगा कि उसने इसकी पुष्टि नहीं की है, जो परिवार के अपने ऐप के लिए सामान्य है।',

  // ---- More from Whoop and Wyze: Body, Exercise and the Whoop card
  'Deep sleep': 'गहरी नींद',
  'REM sleep': 'REM नींद',
  'Light sleep': 'हल्की नींद',
  'Awake in bed': 'बिस्तर में जागे हुए',
  'Wake-ups in the night': 'रात में कितनी बार जागे',
  'Whoop sleep need': 'Whoop के हिसाब से ज़रूरी नींद',
  'Whoop sleep consistency': 'Whoop नींद की नियमितता',
  'Energy burned': 'खर्च हुई ऊर्जा',
  'Muscle mass': 'मांसपेशियों का वज़न',
  'Body water': 'शरीर में पानी',
  'Bone mass': 'हड्डियों का वज़न',
  Protein: 'प्रोटीन',
  'Visceral fat': 'पेट के अंदर की चर्बी',
  BMR: 'BMR',
  'Metabolic age': 'मेटाबॉलिक उम्र',
  'Max heart rate': 'अधिकतम धड़कन',
  'As the band worked it out from movement and heart rate. Bands are rougher at telling sleep stages apart than at telling sleep from waking, so the trend says more than one night.':
    'बैंड ने हरकत और धड़कन से इसका अंदाज़ा लगाया। बैंड नींद के चरणों को अलग करने में, सोने और जागने को अलग करने से कम सटीक होते हैं, इसलिए एक रात से ज़्यादा रुझान बताता है।',
  'The scale estimates this from a small current through the feet, with the height, age and sex set in its app. It moves with how much someone has drunk and when, so compare weigh-ins made at the same time of day.':
    'तराज़ू पैरों से गुज़रने वाले हल्के करंट और उसके ऐप में डाली गई लंबाई, उम्र और लिंग से इसका अंदाज़ा लगाता है। यह इस पर बदलता है कि कितना और कब पानी पिया, इसलिए दिन के एक ही समय के वज़न की तुलना करें।',
  'Time awake between first falling asleep and getting up, as the band worked it out.': 'पहली बार सोने से लेकर उठने तक जागे रहने का समय, बैंड के अंदाज़े से।',
  'How many times the band saw sleep broken, however briefly.': 'बैंड ने कितनी बार नींद टूटती देखी, चाहे थोड़ी देर के लिए ही।',
  'Whoop’s estimate of the sleep that night called for: the usual need, plus sleep owed and the day’s strain, less any naps.':
    'उस रात कितनी नींद चाहिए थी, इसका Whoop का अंदाज़ा: सामान्य ज़रूरत, साथ में बकाया नींद और दिन का स्ट्रेन, झपकियाँ घटाकर।',
  'How close the times of going to sleep and waking were to the days before.': 'सोने और जागने का समय पिछले दिनों से कितना मिलता था।',
  'The whole day’s, resting included, as the band estimated it from heart rate. An estimate like this can be off by a fair margin.':
    'पूरे दिन की, आराम के समय समेत, जैसा बैंड ने धड़कन से अंदाज़ा लगाया। ऐसा अंदाज़ा काफ़ी गलत भी हो सकता है।',
  'This isn’t bone density: it can’t show thinning bones.': 'यह हड्डियों का घनत्व नहीं है: इससे कमज़ोर होती हड्डियों का पता नहीं चलता।',
  'The scale’s own rating of fat around the organs, not a measurement.': 'अंगों के आसपास की चर्बी की तराज़ू की अपनी रेटिंग, कोई माप नहीं।',
  'Energy the body uses a day at rest, worked out by the scale from weight, height, age and its body fat estimate.':
    'आराम की हालत में शरीर एक दिन में जितनी ऊर्जा खर्च करता है, जिसे तराज़ू वज़न, लंबाई, उम्र और चर्बी के अपने अंदाज़े से निकालता है।',
  'The scale’s own score, comparing its BMR estimate with others of each age. It isn’t a medical measure.':
    'तराज़ू का अपना स्कोर, जो उसके BMR अंदाज़े की तुलना हर उम्र के लोगों से करता है। यह कोई डॉक्टरी माप नहीं है।',
  'Whoop’s estimate of the highest your heart can beat. Its heart-rate zones are counted from it.':
    'आपका दिल ज़्यादा से ज़्यादा कितनी तेज़ धड़क सकता है, इसका Whoop का अंदाज़ा। उसके हार्ट-रेट ज़ोन इसी से गिने जाते हैं।',
  'Whoop strain {n}': 'Whoop स्ट्रेन {n}',
  'average {n} bpm': 'औसत {n} bpm',
  'highest {n} bpm': 'सबसे ज़्यादा {n} bpm',
  '{n} kcal': '{n} kcal',
  'Minutes in heart-rate zones 1 to 5: {list}': 'हार्ट-रेट ज़ोन 1 से 5 में मिनट: {list}',
  'Connected before TabberHealth asked for workouts, height, weight and max heart rate. Sign in again to bring those in too.':
    'TabberHealth के वर्कआउट, लंबाई, वज़न और अधिकतम धड़कन माँगने से पहले जोड़ा गया था। इन्हें भी लाने के लिए फिर से साइन इन करें।',
  'Connected before TabberHealth asked for workouts. Sign in again to bring those in too.':
    'TabberHealth के वर्कआउट माँगने से पहले जोड़ा गया था। इन्हें भी लाने के लिए फिर से साइन इन करें।',
  'Connected before TabberHealth asked for height, weight and max heart rate. Sign in again to bring those in too.':
    'TabberHealth के लंबाई, वज़न और अधिकतम धड़कन माँगने से पहले जोड़ा गया था। इन्हें भी लाने के लिए फिर से साइन इन करें।',
  'If Whoop won’t let you, a household admin first ticks them for your app on Whoop’s developer dashboard.':
    'अगर Whoop न करने दे, तो परिवार का एडमिन पहले Whoop के डेवलपर डैशबोर्ड पर आपके ऐप के लिए इन्हें टिक करे।',
};
