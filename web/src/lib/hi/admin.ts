/** Hindi for the admin screens: a draft an AI wrote, awaiting a Hindi reader's review, as hi.ts says. Keys are the English text. */
export const HI_ADMIN: Record<string, string> = {
  // ---- Settings → Connections (ConnectionsTab.tsx). Product names, the fields Epic, Whoop and Wyze show, and addresses stay in Latin letters.
  'Connected. Bringing records in now.': 'जुड़ गया। अब रिकॉर्ड लाए जा रहे हैं।',
  'Bring someone’s readings in from their devices and their records from their health system’s patient portal, and keep them up to date.':
    'किसी की रीडिंग उनके डिवाइस से, और उनके रिकॉर्ड उनके अस्पताल के मरीज़ पोर्टल से लाएँ, और उन्हें ताज़ा रखें।',
  'Records only come in. TabberHealth signs in where you say and asks for that person’s own records; nothing about anyone’s health is sent out.':
    'रिकॉर्ड सिर्फ़ अंदर आते हैं। TabberHealth वहीं साइन इन करता है जहाँ आप कहें, और उसी व्यक्ति के अपने रिकॉर्ड माँगता है; किसी की सेहत के बारे में कुछ भी बाहर नहीं भेजा जाता।',
  'Not connected.': 'जुड़ा नहीं।',
  'Not available on this server': 'इस सर्वर पर उपलब्ध नहीं',
  'It needs the outside addresses it may reach to be listed in TabberHealth’s settings on the server, and this server’s own address. The install guide’s “Connections” section says how.':
    'इसके लिए सर्वर पर TabberHealth की सेटिंग्स में वे बाहरी पते लिखे होने चाहिए जिन तक यह पहुँच सकता है, और इस सर्वर का अपना पता भी। इंस्टॉल गाइड के “Connections” हिस्से में इसका तरीका लिखा है।',
  // the household's settings
  'The client ID from the app your household registered at fhir.epic.com (or with another health system). One registration covers every hospital that uses Epic. A client secret is only needed for a confidential app, which can keep checking without anyone signing in again. Epic gives each hospital its own, which you add when you first connect it; one entered here is used for any hospital without its own.':
    'उस ऐप का client ID जिसे आपके घर ने fhir.epic.com पर (या किसी दूसरे हेल्थ सिस्टम के पास) रजिस्टर किया है। एक ही रजिस्ट्रेशन Epic इस्तेमाल करने वाले हर अस्पताल के लिए काफ़ी है। client secret सिर्फ़ confidential ऐप के लिए चाहिए, जो बिना किसी के दोबारा साइन इन किए जाँच करता रह सकता है। Epic हर अस्पताल के लिए अलग secret देता है, जिसे आप उस अस्पताल को पहली बार जोड़ते समय डालते हैं; यहाँ डाला गया secret हर उस अस्पताल के लिए इस्तेमाल होता है जिसका अपना नहीं है।',
  'The client ID and secret from the app your household registered on Whoop’s developer dashboard.':
    'उस ऐप का client ID और secret जिसे आपके घर ने Whoop के developer dashboard पर रजिस्टर किया है।',
  'Nothing to register for the household: each person signs in with their own Wyze account and the developer key they make at Wyze.':
    'घर के लिए कुछ रजिस्टर नहीं करना है: हर व्यक्ति अपने Wyze खाते से और Wyze पर बनाई अपनी developer key से साइन इन करता है।',
  'Checking every {n} hours': 'हर {n} घंटे में जाँच होगी',
  'For the household': 'घर के लिए',
  'Only you, as a household admin, see this. Turn on what your household uses, with the app registration you made for it. Then anyone who keeps a person’s record can connect it below.':
    'इसे सिर्फ़ आप, घर के एडमिन के तौर पर, देखते हैं। आपका घर जो इस्तेमाल करता है उसे चालू करें, उसके लिए किए गए ऐप रजिस्ट्रेशन के साथ। फिर जो भी किसी का रिकॉर्ड रखता है, वह नीचे उसे जोड़ सकता है।',
  'Hospital records': 'अस्पताल के रिकॉर्ड',
  'hospital records': 'अस्पताल के रिकॉर्ड',
  'Wyze scale': 'Wyze वज़न मशीन',
  'Check hospital records every': 'अस्पताल के रिकॉर्ड हर इतने समय में जाँचें',
  '6 hours': '6 घंटे',
  '12 hours': '12 घंटे',
  day: 'दिन',
  'What this server may reach': 'यह सर्वर किन जगहों तक पहुँच सकता है',
  'Set by whoever runs the server: {hosts}. Nothing else outside your home can be reached by a connection.':
    'सर्वर चलाने वाले ने तय किया है: {hosts}। कोई कनेक्शन आपके घर के बाहर और किसी जगह तक नहीं पहुँच सकता।',
  'The address to register as the redirect (callback) address: {address}': 'redirect (callback) पते के तौर पर दर्ज करने वाला पता: {address}',
  'Checking Whoop and Wyze at {times}': 'Whoop और Wyze की जाँच {times} बजे होगी',
  'Check Whoop and Wyze every day at': 'Whoop और Wyze को हर दिन इस समय जाँचें',
  'Time {n}': 'समय {n}',
  'Add a time': 'समय जोड़ें',
  'On the server’s clock. A device’s readings come in at these times, or when someone presses Check now.':
    'सर्वर की घड़ी के हिसाब से। डिवाइस की रीडिंग इन्हीं समयों पर आती हैं, या जब कोई “अभी जाँचें” दबाए।',
  'Secret replaced for {name}': '{name} का secret बदल दिया',
  'Secret forgotten for {name}': '{name} का secret भुला दिया',
  'Each hospital’s secret': 'हर अस्पताल का secret',
  'New secret for {name}': '{name} का नया secret',
  Replace: 'बदलें',
  Forget: 'भुला दें',
  // how long the access lasts
  'Until I take it back': 'जब तक मैं वापस न लूँ',
  '1 year': '1 साल',
  '1 month': '1 महीना',
  '1 week': '1 हफ़्ता',
  'Until a date': 'किसी तारीख तक',
  'Access until {date}.': '{date} तक पहुँच।',
  'Access until {date}. Sign in again before then to keep records coming in.': '{date} तक पहुँच। रिकॉर्ड आते रहें, इसके लिए उससे पहले फिर से साइन इन करें।',
  'Access until you take it back.': 'जब तक आप वापस न लें, तब तक पहुँच।',
  'Access until you take it back. Sign in again before then to keep records coming in.':
    'जब तक आप वापस न लें, तब तक पहुँच। रिकॉर्ड आते रहें, इसके लिए उससे पहले फिर से साइन इन करें।',
  'How long did you allow access?': 'आपने कितने समय के लिए पहुँच दी थी?',
  'The hospital’s page asked when you signed in. Today says so a month before it ends.':
    'साइन इन करते समय अस्पताल के पेज ने यह पूछा था। खत्म होने से एक महीना पहले “आज” में बता दिया जाएगा।',
  'Choose…': 'चुनें…',
  'The day it ends': 'जिस दिन यह खत्म होगी',
  // what hospitals aren't giving
  'What hospitals aren’t giving': 'अस्पताल क्या नहीं दे रहे',
  'A hospital didn’t give {what}: your household’s app registration doesn’t have them yet. At fhir.epic.com, add these to it: {types}. Then each person signs in again, on their card below.':
    'एक अस्पताल ने {what} नहीं दिए: आपके घर के ऐप रजिस्ट्रेशन में ये अभी नहीं हैं। fhir.epic.com पर इसमें ये जोड़ें: {types}। फिर हर व्यक्ति नीचे अपने कार्ड पर फिर से साइन इन करे।',
  'A hospital connection was made before TabberHealth asked for procedures, visit notes, referrals and medicines. Signing in again, on its card below, brings those in too.':
    'एक अस्पताल कनेक्शन तब बना था जब TabberHealth प्रक्रियाएँ, मुलाकात के नोट, रेफ़रल और दवाइयाँ नहीं माँगता था। नीचे उसके कार्ड पर फिर से साइन इन करने से ये भी आ जाएँगे।',
  '{n} hospital connections were made before TabberHealth asked for procedures, visit notes, referrals and medicines. Signing in again, on each card below, brings those in too.':
    '{n} अस्पताल कनेक्शन तब बने थे जब TabberHealth प्रक्रियाएँ, मुलाकात के नोट, रेफ़रल और दवाइयाँ नहीं माँगता था। नीचे हर कार्ड पर फिर से साइन इन करने से ये भी आ जाएँगे।',
  // one service's settings
  '{title} turned on': '{title} चालू हो गया',
  '{title} saved': '{title} सहेज लिया',
  '{title}: client ID': '{title}: client ID',
  '{title}: client secret': '{title}: client secret',
  'Leave empty for a public app.': 'public ऐप के लिए खाली छोड़ दें।',
  'Also ask who cared for them': 'यह भी माँगें कि उनकी देखभाल किसने की',
  'Asks hospitals for who ordered each test, visits and care teams, for the Doctors page. Read-only. Each person has to sign in again for it to start, and a hospital may need these added to your app registration first. Off, the names already on reports are still used.':
    '“डॉक्टर” पेज के लिए अस्पतालों से माँगता है कि हर जाँच किसने लिखी, मुलाकातें और देखभाल करने वाली टीमें। सिर्फ़ पढ़ने के लिए। इसके शुरू होने के लिए हर व्यक्ति को फिर से साइन इन करना होगा, और हो सकता है अस्पताल को पहले ये आपके ऐप रजिस्ट्रेशन में जोड़ने पड़ें। बंद होने पर भी रिपोर्टों पर पहले से लिखे नाम इस्तेमाल होते रहते हैं।',
  'Save {what}': '{what} सहेजें',
  'Can’t connect yet': 'अभी जुड़ नहीं सकता',
  'Saved. {who} needs signing in again, on their card below.': 'सहेज लिया। {who} को नीचे अपने कार्ड पर फिर से साइन इन करना है।',
  Connected: 'जुड़ा है',
  'Saved, and connected for {who}.': 'सहेज लिया, और {who} के लिए जुड़ गया।',
  'Connect Whoop': 'Whoop जोड़ें',
  'Connect Wyze': 'Wyze जोड़ें',
  'Connect a health system': 'अस्पताल जोड़ें',
  'Not connected yet': 'अभी जुड़ा नहीं',
  'Saved, but nobody is connected yet. Next, press {next} on a person’s card below.':
    'सहेज लिया, पर अभी कोई नहीं जुड़ा। अब नीचे किसी व्यक्ति के कार्ड पर “{next}” दबाएँ।',
  // each person's connections
  'There are no records you keep yet.': 'अभी आप किसी का रिकॉर्ड नहीं रखते।',
  'A household admin turns connections on here, in Settings → Connections.': 'घर के एडमिन यहीं, सेटिंग्स → कनेक्शन में, कनेक्शन चालू करते हैं।',
  'Devices and apps': 'डिवाइस और ऐप',
  'a reading a day; flagged on Today when one stops': 'दिन में एक रीडिंग; कोई बंद हो जाए तो “आज” में बताया जाता है',
  '{name}’s devices': '{name} के डिवाइस',
  'Sign in with {name}’s own Whoop account to bring in recovery, sleep, strain and workouts.':
    'रिकवरी, नींद, स्ट्रेन और वर्कआउट लाने के लिए {name} के अपने Whoop खाते से साइन इन करें।',
  'Sign in with {name}’s own Wyze account to bring in weight and body fat.': 'वज़न और शरीर की चर्बी लाने के लिए {name} के अपने Wyze खाते से साइन इन करें।',
  'Nothing connected.': 'कुछ नहीं जुड़ा।',
  'Medical records': 'मेडिकल रिकॉर्ड',
  'a hospital’s patient portal, such as Epic MyChart': 'अस्पताल का मरीज़ पोर्टल, जैसे Epic MyChart',
  '{name}’s medical records': '{name} के मेडिकल रिकॉर्ड',
  'Search for the hospital by name. Each hospital {name} uses is its own connection, so add as many as you need.':
    'अस्पताल को नाम से खोजें। {name} जिस भी अस्पताल में जाते हैं, उसका अलग कनेक्शन होता है, इसलिए जितने चाहिए उतने जोड़ें।',
  'Files you bring in': 'आपकी लाई फ़ाइलें',
  'not live: upload a new export when you want the latest': 'अपने आप ताज़ा नहीं होतीं: सबसे नई जानकारी चाहिए तो नया export अपलोड करें',
  'In the Health app, your picture → Export All Health Data. Weight, blood pressure, heart rate, steps and clinical records. Scales and watches that write to Apple Health come in this way.':
    'Health ऐप में, अपनी तस्वीर → Export All Health Data। वज़न, ब्लड प्रेशर, धड़कन, कदम और क्लिनिकल रिकॉर्ड। जो वज़न मशीनें और घड़ियाँ Apple Health में लिखती हैं, उनकी जानकारी इसी तरह आती है।',
  'On Android, Health Connect → Export. Weight, body fat, sleep, heart rate and more, from any app that writes to it.':
    'Android पर, Health Connect → Export। वज़न, शरीर की चर्बी, नींद, धड़कन और भी बहुत कुछ, हर उस ऐप से जो इसमें लिखता है।',
  'Whoop’s own data export, for the years before a live connection.': 'Whoop का अपना डेटा export, लाइव कनेक्शन से पहले के सालों के लिए।',
  'ABHA and portal downloads.': 'ABHA और पोर्टल से डाउनलोड।',
  'Records downloaded from ABHA or a hospital portal, as PDFs or FHIR files.': 'ABHA या किसी अस्पताल के पोर्टल से डाउनलोड किए रिकॉर्ड, PDF या FHIR फ़ाइलों के रूप में।',
  'Upload an export': 'export अपलोड करें',
  // connecting a Wyze scale
  'Connected. Bringing readings in now.': 'जुड़ गया। अब रीडिंग लाई जा रही हैं।',
  'Connect {name}’s Wyze scale': '{name} की Wyze वज़न मशीन जोड़ें',
  'Connect a Wyze scale': 'Wyze वज़न मशीन जोड़ें',
  Finish: 'पूरा करें',
  Connect: 'जोड़ें',
  Code: 'कोड',
  'The 6-digit code your authenticator app shows for Wyze.': 'आपका authenticator ऐप Wyze के लिए जो 6 अंकों का कोड दिखाता है।',
  'The code Wyze just sent by text message.': 'वह कोड जो Wyze ने अभी SMS से भेजा है।',
  'Getting a Wyze key ID and API key': 'Wyze की Key ID और API key कैसे लें',
  'Open {link} and sign in with the same Wyze account the scale uses.': '{link} खोलें और उसी Wyze खाते से साइन इन करें जिससे वज़न मशीन चलती है।',
  'Press Create an API key. Wyze allows one per account, valid for a year.': 'Create an API key दबाएँ। Wyze हर खाते को एक ही key देता है, जो एक साल चलती है।',
  'Press View, and copy the Key ID and the API Key into the boxes below.': 'View दबाएँ, और Key ID और API Key को नीचे के खानों में कॉपी करें।',
  'Wyze email': 'Wyze ईमेल',
  'Wyze password': 'Wyze पासवर्ड',
  'Sent to Wyze once, to sign in. TabberHealth keeps the access Wyze gives back, not the password or the key, and only reads {name}’s own weigh-ins, not others on the same scale.':
    'साइन इन के लिए एक बार Wyze को भेजा जाता है। TabberHealth वह पहुँच रखता है जो Wyze लौटाता है, पासवर्ड या key नहीं, और सिर्फ़ {name} का अपना वज़न पढ़ता है, उसी मशीन पर दूसरों का नहीं।',
  // one connection's row
  Stale: 'पुराना पड़ गया',
  Disconnected: 'कनेक्शन टूट गया',
  'at {times}': '{times} बजे',
  'every day': 'हर दिन',
  'every {n} hours': 'हर {n} घंटे में',
  'Nothing new': 'कुछ नया नहीं',
  'Open Review': 'जाँच खोलें',
  'Open Records': 'रिकॉर्ड खोलें',
  'First connected {date}': 'पहली बार {date} को जुड़ा',
  'Connected since {date}': '{date} से जुड़ा है',
  'This Whoop account is in the name of {who}, which doesn’t look like {name}. Nothing comes in until you say it’s theirs.':
    'यह Whoop खाता {who} के नाम पर है, जो {name} नहीं लगते। जब तक आप न बताएँ कि यह उन्हीं का है, कुछ नहीं आएगा।',
  'someone else': 'किसी और',
  'A download from here is in another name or birth date, so it waits for you to say whose it is. {link}':
    'यहाँ से आया एक डाउनलोड किसी दूसरे नाम या जन्मतिथि का है, इसलिए यह आपके बताने का इंतज़ार कर रहा है कि यह किसका है। {link}',
  '{n} downloads from here are in another name or birth date, so they wait for you to say whose they are. {link}':
    'यहाँ से आए {n} डाउनलोड किसी दूसरे नाम या जन्मतिथि के हैं, इसलिए ये आपके बताने का इंतज़ार कर रहे हैं कि ये किसके हैं। {link}',
  'A download from here couldn’t be read, so it isn’t in the record yet. {link} and press Try again.':
    'यहाँ से आया एक डाउनलोड पढ़ा नहीं जा सका, इसलिए यह अभी रिकॉर्ड में नहीं है। {link} और “फिर कोशिश करें” दबाएँ।',
  '{n} downloads from here couldn’t be read, so they aren’t in the record yet. {link} and press Try again.':
    'यहाँ से आए {n} डाउनलोड पढ़े नहीं जा सके, इसलिए ये अभी रिकॉर्ड में नहीं हैं। {link} और “फिर कोशिश करें” दबाएँ।',
  'Connected before TabberHealth asked for procedures, visit notes, referrals and medicines. Sign in again to bring those in too.':
    'यह तब जुड़ा था जब TabberHealth प्रक्रियाएँ, मुलाकात के नोट, रेफ़रल और दवाइयाँ नहीं माँगता था। इन्हें भी लाने के लिए फिर से साइन इन करें।',
  '{name} didn’t give {what}, because your household’s app registration doesn’t have it yet. Once a household admin adds it at fhir.epic.com, sign in again.':
    '{name} ने {what} नहीं दिया, क्योंकि आपके घर के ऐप रजिस्ट्रेशन में यह अभी नहीं है। जब घर के एडमिन इसे fhir.epic.com पर जोड़ दें, तब फिर से साइन इन करें।',
  '{name} didn’t give {what}, because your household’s app registration doesn’t have them yet. Once a household admin adds them at fhir.epic.com, sign in again.':
    '{name} ने {what} नहीं दिए, क्योंकि आपके घर के ऐप रजिस्ट्रेशन में ये अभी नहीं हैं। जब घर के एडमिन इन्हें fhir.epic.com पर जोड़ दें, तब फिर से साइन इन करें।',
  'Last check, {when}: {summary}': 'आखिरी जाँच, {when}: {summary}',
  'Newest reading {date}.': 'सबसे नई रीडिंग {date} की।',
  'No readings yet.': 'अभी कोई रीडिंग नहीं।',
  'Nothing new for a couple of days: check it’s being worn and its app has synced, then press Check now.':
    'दो-एक दिन से कुछ नया नहीं आया: देख लें कि इसे पहना जा रहा है और इसका ऐप सिंक हुआ है, फिर “अभी जाँचें” दबाएँ।',
  'Nothing has come in for longer than it should: the last check that worked was {when}. Press Check now to try again, or Sign in again if it keeps happening.':
    'जितना समय होना चाहिए, उससे ज़्यादा समय से कुछ नहीं आया: आखिरी सफल जाँच {when} को हुई थी। फिर कोशिश के लिए “अभी जाँचें” दबाएँ, या ऐसा बार-बार हो तो “फिर से साइन इन करें”।',
  'Nothing has come in for longer than it should. Press Check now to try again, or Sign in again if it keeps happening.':
    'जितना समय होना चाहिए, उससे ज़्यादा समय से कुछ नहीं आया। फिर कोशिश के लिए “अभी जाँचें” दबाएँ, या ऐसा बार-बार हो तो “फिर से साइन इन करें”।',
  'Checks {when}.': '{when} जाँच होती है।',
  'Checks {when}, next {next}.': '{when} जाँच होती है, अगली {next} को।',
  'Bringing records in now': 'अब रिकॉर्ड लाए जा रहे हैं',
  Disconnect: 'कनेक्शन हटाएँ',
  'Disconnect {name}?': '{name} का कनेक्शन हटाएँ?',
  'Disconnected, and its access was taken back': 'कनेक्शन हटा दिया, और उसकी पहुँच वापस ले ली गई',
  'Disconnected. TabberHealth forgot its access.': 'कनेक्शन हटा दिया। TabberHealth ने उसकी पहुँच भुला दी।',
  'TabberHealth stops checking and forgets its access to {name}’s records there. What it already brought in stays in the record.':
    'TabberHealth वहाँ जाँच करना बंद कर देगा और {name} के रिकॉर्ड तक अपनी पहुँच भुला देगा। जो पहले से आ चुका है, वह रिकॉर्ड में बना रहेगा।',
  'Some health systems can only take the access back from their own portal. Look for “apps” or “sharing” there.':
    'कुछ अस्पताल पहुँच सिर्फ़ अपने पोर्टल से ही वापस ले सकते हैं। वहाँ “apps” या “sharing” ढूँढें।',
  // finding a hospital and connecting it
  'Find the hospital or clinic': 'अस्पताल या क्लिनिक ढूँढें',
  'Search by the name you know it by. You don’t need to know what software it uses: most large US hospitals run their patient portal on Epic, often under a name of their own.':
    'उस नाम से खोजें जिससे आप इसे जानते हैं। यह जानना ज़रूरी नहीं कि यह कौन-सा सॉफ़्टवेयर इस्तेमाल करता है: अमेरिका के ज़्यादातर बड़े अस्पताल अपना मरीज़ पोर्टल Epic पर चलाते हैं, अक्सर अपने ही किसी नाम से।',
  'For example, Mayo Clinic': 'जैसे, Mayo Clinic',
  'No hospital by that name in this server’s list.': 'इस सर्वर की सूची में इस नाम का कोई अस्पताल नहीं है।',
  Hospitals: 'अस्पताल',
  'Already connected': 'पहले से जुड़ा है',
  'Waiting for your household admin to add its secret.': 'घर के एडमिन के इसका secret जोड़ने का इंतज़ार है।',
  'Ready to connect': 'जोड़ने के लिए तैयार',
  'Not allowed on this server yet. It needs {host}.': 'इस सर्वर पर अभी इसकी अनुमति नहीं है। इसके लिए {host} चाहिए।',
  'Not set up on this server yet. Ask your household admin.': 'इस सर्वर पर अभी यह सेट नहीं है। घर के एडमिन से पूछें।',
  'this hospital': 'इस अस्पताल',
  'Connect {name}’s health system': '{name} का अस्पताल जोड़ें',
  'You’ll sign in at the health system’s own page, as you do for its patient portal.':
    'आप अस्पताल के अपने पेज पर साइन इन करेंगे, जैसे उसके मरीज़ पोर्टल के लिए करते हैं।',
  'Continue to sign in': 'साइन इन के लिए आगे बढ़ें',
  'It isn’t listed. Enter its address instead': 'यह सूची में नहीं है। इसकी जगह इसका पता डालें',
  'The health system’s FHIR address': 'अस्पताल का FHIR पता',
  'It starts with https:// and often ends in /api/FHIR/R4. Epic lists every health system’s at {link}.':
    'यह https:// से शुरू होता है और अक्सर /api/FHIR/R4 पर खत्म होता है। Epic हर अस्पताल का पता {link} पर देता है।',
  'What to call it (optional)': 'इसे क्या नाम दें (ज़रूरी नहीं)',
  'For example the hospital’s name': 'जैसे अस्पताल का नाम',
  'Client secret for {name}': '{name} के लिए client secret',
  'Client secret for {name} (optional)': '{name} के लिए client secret (ज़रूरी नहीं)',
  'Each hospital has its own. In Epic it’s under Build Apps, Review & Manage Downloads, then this hospital. It’s saved encrypted, and you only add it once.':
    'हर अस्पताल का अपना होता है। Epic में यह Build Apps, Review & Manage Downloads, फिर इस अस्पताल के अंदर मिलता है। यह एन्क्रिप्ट करके सहेजा जाता है, और इसे सिर्फ़ एक बार डालना होता है।',

  // ---- Settings → Accounts (AdminTabs.tsx)
  '{name} can no longer sign in': '{name} अब साइन इन नहीं कर सकते',
  'Add an account': 'खाता जोड़ें',
  'Accounts are who signs in. There is no self sign-up: only people you add here can sign in, with a password or single sign-on.':
    'खाते वे हैं जो साइन इन करते हैं। कोई खुद से खाता नहीं बना सकता: सिर्फ़ वही लोग साइन इन कर सकते हैं जिन्हें आप यहाँ जोड़ें, पासवर्ड से या single sign-on से।',
  Admin: 'एडमिन',
  'Single sign-on': 'Single sign-on',
  'To let an account see someone’s health record, give it access under People and access.':
    'किसी खाते को किसी का स्वास्थ्य रिकॉर्ड दिखाने के लिए, उसे “लोग और पहुँच” में पहुँच दें।',
  'Remove account': 'खाता हटाएँ',
  'They will no longer be able to sign in. Health records stay as they are; only this account’s access goes.':
    'वे अब साइन इन नहीं कर पाएँगे। स्वास्थ्य रिकॉर्ड जैसे हैं वैसे ही रहेंगे; सिर्फ़ इस खाते की पहुँच हटेगी।',
  'Enter an email address.': 'ईमेल पता डालें।',
  'A password needs at least 10 characters.': 'पासवर्ड में कम से कम 10 अक्षर होने चाहिए।',
  '{name} can now sign in': '{name} अब साइन इन कर सकते हैं',
  'Add account': 'खाता जोड़ें',
  'Leave blank if they’ll use single sign-on. At least 10 characters otherwise.': 'अगर वे single sign-on इस्तेमाल करेंगे तो खाली छोड़ दें। नहीं तो कम से कम 10 अक्षर।',
  'Their own record': 'उनका अपना रिकॉर्ड',
  'If their health record is already here, link it so they own it': 'अगर उनका स्वास्थ्य रिकॉर्ड पहले से यहाँ है, तो उसे जोड़ दें ताकि वह उनका अपना हो',
  'None, or add it later': 'कोई नहीं, या बाद में जोड़ें',
  'Large text and only Today, Medicines and Visits. Good for parents.': 'बड़े अक्षर और सिर्फ़ आज, दवाइयाँ और मुलाकातें। माता-पिता के लिए अच्छा।',
  'Manages accounts, AI and backups. Doesn’t grant health data.': 'खाते, AI और बैकअप संभालते हैं। इससे स्वास्थ्य की जानकारी देखने की पहुँच नहीं मिलती।',

  // ---- Settings → AI
  'Turn the AI off? TabberHealth forgets the address, key and model. Your records stay as they are.':
    'AI बंद करें? TabberHealth पता, key और मॉडल भुला देगा। आपके रिकॉर्ड जैसे हैं वैसे ही रहेंगे।',
  'AI turned off': 'AI बंद कर दिया',
  '◆ Outside your network': '◆ आपके नेटवर्क के बाहर',
  'Couldn’t tell': 'पता नहीं चल सका',
  'TabberHealth uses a language model to read reports and answer questions. Run one on your own network, or try a cloud service with your own key. TabberHealth checks what the model can do and adapts.':
    'TabberHealth रिपोर्टें पढ़ने और सवालों के जवाब देने के लिए एक भाषा मॉडल (AI) इस्तेमाल करता है। इसे अपने नेटवर्क पर चलाएँ, या अपनी key से कोई क्लाउड सेवा आज़माएँ। TabberHealth जाँचता है कि मॉडल क्या कर सकता है, और उसी हिसाब से ढल जाता है।',
  '● Connected': '● जुड़ा है',
  '○ Not connected': '○ जुड़ा नहीं',
  'Your own server': 'आपका अपना सर्वर',
  'Where it runs': 'कहाँ चलता है',
  'Not tested yet': 'अभी जाँचा नहीं',
  'Model check': 'मॉडल की जाँच',
  'Not checked yet: Test, then Check below': 'अभी जाँचा नहीं: नीचे पहले “जाँचें” (Test), फिर “जाँचें” (Check) दबाएँ',
  'Turn AI off': 'AI बंद करें',
  'Change the AI': 'AI बदलें',
  'AI settings saved': 'AI की सेटिंग्स सहेज लीं',

  // ---- Settings → Backups
  'Backup made.': 'बैकअप बन गया।',
  'The backup didn’t finish.': 'बैकअप पूरा नहीं हुआ।',
  'An encrypted copy of the database and every document, made each night and kept for as many days as you choose.':
    'डेटाबेस और हर दस्तावेज़ की एन्क्रिप्टेड कॉपी, जो हर रात बनती है और उतने दिन रखी जाती है जितने आप चुनें।',
  'Saved backups': 'सहेजे गए बैकअप',
  'Folder on the server: {folder}': 'सर्वर पर फ़ोल्डर: {folder}',
  'Back up now': 'अभी बैकअप लें',
  'Set a passphrase or key below to turn backups on.': 'बैकअप चालू करने के लिए नीचे पासफ़्रेज़ या key डालें।',
  Made: 'कब बना',
  Size: 'आकार',
  'No backups yet.': 'अभी कोई बैकअप नहीं।',
  'To restore, start TabberHealth on an empty data folder and run {cmd} with the passphrase. The documentation has the full steps.':
    'वापस लाने के लिए, TabberHealth को एक खाली डेटा फ़ोल्डर पर चालू करें और पासफ़्रेज़ के साथ {cmd} चलाएँ। पूरे चरण दस्तावेज़ों में लिखे हैं।',
  'How backups are made': 'बैकअप कैसे बनते हैं',
  'Backup settings saved': 'बैकअप की सेटिंग्स सहेज लीं',

  // ---- Settings → Notifications
  'Addresses start with http:// or https://.': 'पते http:// या https:// से शुरू होते हैं।',
  'Notification settings saved': 'सूचना की सेटिंग्स सहेज लीं',
  '✓ Checked in. Your monitor should show TabberHealth as up.': '✓ हाज़िरी लग गई। आपके मॉनिटर में TabberHealth चालू दिखना चाहिए।',
  'The monitor didn’t answer. Check the address.': 'मॉनिटर ने जवाब नहीं दिया। पता जाँच लें।',
  'Medicine reminders go to your phone through ntfy or Home Assistant, both of which you run yourself. The household’s addresses below get every one: each names the person and the medicines, and the evening check-in reminder names who hasn’t checked in yet. When reports have been read, a message says how many values are ready to review, and nothing about whose they are or what they say.':
    'दवा के रिमाइंडर ntfy या Home Assistant से आपके फ़ोन पर आते हैं, और ये दोनों आप खुद चलाते हैं। नीचे दिए घर के पतों पर हर रिमाइंडर जाता है: हर एक में व्यक्ति और दवाइयों के नाम होते हैं, और शाम के हाल बताने वाले रिमाइंडर में उनके नाम होते हैं जिन्होंने अभी हाल नहीं बताया। रिपोर्टें पढ़ ली जाने पर एक संदेश बताता है कि कितने नतीजे जाँच के लिए तैयार हैं, पर यह नहीं कि वे किसके हैं या उनमें क्या लिखा है।',
  'Because reminders name people and their medicines, TabberHealth sends them only to a server on your network, unless whoever runs this server allowed an outside one in TABBERHEALTH_OUTSIDE_HOSTS, and then only over https.':
    'क्योंकि रिमाइंडर में लोगों और उनकी दवाइयों के नाम होते हैं, TabberHealth इन्हें सिर्फ़ आपके नेटवर्क के सर्वर पर भेजता है, जब तक इस सर्वर को चलाने वाले ने TABBERHEALTH_OUTSIDE_HOSTS में किसी बाहरी सर्वर की अनुमति न दी हो, और तब भी सिर्फ़ https से।',
  'Each person can also get reminders on their own phone. In Settings → You and display they choose a topic on this ntfy server, so it needs the ntfy address. Their own reminders come there without their name. Someone else’s come there, named, only when both say yes: they ask for them, and the person whose record it is allows it under People and access (for a child, or anyone without a login, someone who looks after them does). Emergency-only access never gets them.':
    'हर व्यक्ति अपने फ़ोन पर भी रिमाइंडर पा सकता है। सेटिंग्स → आप और दिखावट में वे इस ntfy सर्वर पर एक टॉपिक चुनते हैं, इसलिए इसके लिए ntfy पता चाहिए। उनके अपने रिमाइंडर वहाँ बिना उनके नाम के आते हैं। किसी और के रिमाइंडर वहाँ नाम के साथ तभी आते हैं जब दोनों हाँ कहें: वे इन्हें माँगें, और जिसका रिकॉर्ड है वह “लोग और पहुँच” में इसकी अनुमति दे (बच्चे के लिए, या जिसका लॉगिन नहीं है उसके लिए, उनकी देखभाल करने वाला देता है)। सिर्फ़-आपातकाल वाली पहुँच को ये कभी नहीं मिलते।',
  'ntfy topic address': 'ntfy टॉपिक का पता',
  'For example http://192.168.1.20:8090/tabberhealth-family, on your network': 'जैसे http://192.168.1.20:8090/tabberhealth-family, आपके नेटवर्क पर',
  'Home Assistant webhook': 'Home Assistant webhook',
  'The full webhook address from an automation’s webhook trigger': 'किसी automation के webhook trigger से पूरा webhook पता',
  'Evening check-in reminder': 'शाम को हाल बताने का रिमाइंडर',
  'A nudge at this time for anyone who has checked in this month but not today. Leave empty for none.':
    'इस समय उन सबको याद दिलाया जाता है जिन्होंने इस महीने हाल बताया है पर आज नहीं। कोई रिमाइंडर न चाहिए तो खाली छोड़ दें।',
  'Let a monitor watch TabberHealth': 'किसी मॉनिटर को TabberHealth पर नज़र रखने दें',
  'If TabberHealth or its server goes down, it can’t tell you itself. Give it the check-in address of a monitor you already run (an Uptime Kuma “push” monitor, or Healthchecks.io) and TabberHealth checks in every five minutes. When the check-ins stop, the monitor alerts you. A check-in carries no data about anyone.':
    'अगर TabberHealth या उसका सर्वर बंद हो जाए, तो वह खुद आपको नहीं बता सकता। इसे किसी ऐसे मॉनिटर का check-in पता दें जो आप पहले से चलाते हैं (Uptime Kuma का “push” मॉनिटर, या Healthchecks.io), और TabberHealth हर पाँच मिनट में हाज़िरी लगाएगा। हाज़िरी रुकने पर मॉनिटर आपको अलर्ट करेगा। हाज़िरी में किसी के बारे में कोई जानकारी नहीं होती।',
  'Set on the server (TABBERHEALTH_HEARTBEAT_URL); it’s checking in.': 'सर्वर पर सेट है (TABBERHEALTH_HEARTBEAT_URL); हाज़िरी लग रही है।',
  'Check in now': 'अभी हाज़िरी लगाएँ',
  'Check-in address': 'check-in पता',
  'For example https://status.example.com/api/push/… or https://hc-ping.com/…': 'जैसे https://status.example.com/api/push/… या https://hc-ping.com/…',
  'Also turn the monitor red when Health lists a problem': 'जब “सिस्टम की सेहत” में कोई समस्या दिखे, तब मॉनिटर को भी लाल करें',
  'Sends only how many problems there are, such as a failed backup.': 'सिर्फ़ यह भेजता है कि कितनी समस्याएँ हैं, जैसे कोई बैकअप जो नहीं बना।',

  // ---- Settings → Health
  'Health of this install': 'इस इंस्टॉल की सेहत',
  'Checked every few seconds while this page is open.': 'जब तक यह पेज खुला है, हर कुछ सेकंड में जाँचा जाता है।',
  Version: 'वर्ज़न',
  Database: 'डेटाबेस',
  '● Working': '● चल रहा है',
  'Background jobs waiting': 'इंतज़ार में पड़े पीछे के काम',
  'Free disk space': 'डिस्क में खाली जगह',
  'Last backup': 'आखिरी बैकअप',
  '◆ None yet': '◆ अभी कोई नहीं',
  'What leaves this server': 'इस सर्वर से क्या बाहर जाता है',

  // ---- Labs → Compare (LabsCompare.tsx, labs/CompareTable.tsx)
  'Ask how {names} moved together…': 'पूछें कि {names} साथ-साथ कैसे बदले…',
  'Pick two to four markers': 'दो से चार जाँचें चुनें',
  'Choose in Labs': 'लैब में चुनें',
  'Tick the boxes beside markers in Labs. They are drawn on one time axis, with medicines underneath, so you can see what moved together.':
    'लैब में जाँचों के बगल वाले खानों पर टिक करें। ये एक ही समय-रेखा पर दिखाई जाती हैं, नीचे दवाइयों के साथ, ताकि आप देख सकें कि क्या साथ-साथ बदला।',
  'On one time axis, with medicines underneath': 'एक ही समय-रेखा पर, नीचे दवाइयों के साथ',
  'Compare periods': 'दो समय की तुलना',
  'Drop a pin on a date, such as when a medicine started, to see the averages before and after.':
    'किसी तारीख पर पिन लगाएँ, जैसे जब कोई दवा शुरू हुई, ताकि उससे पहले और बाद का औसत दिखे।',
  'Pin on': 'पिन की तारीख',
  'Remove pin': 'पिन हटाएँ',
  '{name} start · {date}': '{name} की शुरुआत · {date}',
  'Pin on a medicine start': 'किसी दवा के शुरू होने की तारीख पर पिन लगाएँ',
  'No results yet': 'अभी कोई नतीजा नहीं',
  'Medicines on the same timeline': 'उसी समय-रेखा पर दवाइयाँ',
  'No marker has results on both sides of this date yet.': 'अभी किसी जाँच के नतीजे इस तारीख के दोनों तरफ़ नहीं हैं।',
  After: 'बाद',
  Tests: 'जाँचें',
};
