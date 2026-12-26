"""Vetted reply templates in English, Hinglish, Hindi (Devanagari) and Tamil (Tamil script).

Every customer-facing sentence the agent sends comes from here, so we can guarantee by
construction (and by test) that no reply promises a refund, discount or free delivery.
The LLM is used for understanding only, never for wording.
"""
from __future__ import annotations

from datetime import date

LANGS = ("en", "hinglish", "hi", "ta")

SLOT_NAME = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}
WEEKDAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FIELD_NAME = {
    "en": {"line1": "house/flat number and street", "landmark": "a nearby landmark", "pincode": "the 6-digit pincode"},
    "hinglish": {"line1": "ghar/flat number aur street", "landmark": "paas ka koi landmark", "pincode": "6 digit ka pincode"},
    "hi": {"line1": "घर/फ्लैट नंबर और गली", "landmark": "पास का कोई लैंडमार्क", "pincode": "6 अंकों का पिनकोड"},
    "ta": {"line1": "வீடு/ஃபிளாட் எண் மற்றும் தெரு", "landmark": "அருகிலுள்ள அடையாளம்", "pincode": "6 இலக்க பின்கோடு"},
}
GREET = {
    "friendly": {"en": "Hi {name},", "hinglish": "Hi {name},", "hi": "नमस्ते {name},", "ta": "வணக்கம் {name},"},
    "formal": {"en": "Dear {name},", "hinglish": "Namaste {name} ji,", "hi": "आदरणीय {name} जी,", "ta": "அன்புள்ள {name},"},
    "casual": {"en": "Hey {name}!", "hinglish": "Hey {name}!", "hi": "हे {name}!", "ta": "ஹாய் {name}!"},
}

T: dict[str, dict[str, str]] = {
    # ------------------------------------------------------------------ openers (per NDR reason)
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "{greet} this is Dellivery about your {brand} order ({item}). Our delivery partner couldn't reach you. When should we try again? Please tell me a day (within the next 3 days, not Sunday) and a slot: morning, afternoon or evening.",
        "hinglish": "{greet} Dellivery se aapke {brand} order ({item}) ke baare mein. Hamare delivery partner aap tak pahunch nahi paaye. Dobara kab try karein? Please din bataiye (agle 3 din mein, Sunday chhodkar) aur slot: subah, dopahar ya shaam.",
        "hi": "{greet} Dellivery की ओर से आपके {brand} ऑर्डर ({item}) के बारे में संदेश। हमारा डिलीवरी पार्टनर आप तक नहीं पहुँच पाया। हम दोबारा कब कोशिश करें? कृपया दिन बताइए (अगले 3 दिनों में, रविवार छोड़कर) और समय: सुबह, दोपहर या शाम।",
        "ta": "{greet} உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து செய்தி. எங்கள் டெலிவரி பார்ட்னரால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. எப்போது மீண்டும் முயற்சிக்கலாம்? தயவுசெய்து நாள் (அடுத்த 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம்: காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "{greet} this is Dellivery about your {brand} order ({item}). You asked for delivery at a later time. Which day (within the next 3 days, not Sunday) and slot (morning, afternoon or evening) suits you?",
        "hinglish": "{greet} Dellivery se aapke {brand} order ({item}) ke baare mein. Aapne baad mein delivery maangi thi. Kaunsa din (agle 3 din mein, Sunday chhodkar) aur slot (subah, dopahar ya shaam) theek rahega?",
        "hi": "{greet} Dellivery की ओर से आपके {brand} ऑर्डर ({item}) के बारे में संदेश। आपने बाद में डिलीवरी माँगी थी। कौन सा दिन (अगले 3 दिनों में, रविवार छोड़कर) और समय (सुबह, दोपहर या शाम) ठीक रहेगा?",
        "ta": "{greet} உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து செய்தி. நீங்கள் பிறகு டெலிவரி செய்யக் கேட்டிருந்தீர்கள். எந்த நாள் (அடுத்த 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம் (காலை, மதியம் அல்லது மாலை) உங்களுக்கு ஏற்றது?",
    },
    "open_ADDRESS_ISSUE": {
        "en": "{greet} this is Dellivery about your {brand} order ({item}). Our delivery partner couldn't find your address. Please send your house/flat number, a nearby landmark and the 6-digit pincode.",
        "hinglish": "{greet} Dellivery se aapke {brand} order ({item}) ke baare mein. Hamare delivery partner ko aapka address nahi mila. Please ghar/flat number, paas ka koi landmark aur 6 digit ka pincode bhejiye.",
        "hi": "{greet} Dellivery की ओर से आपके {brand} ऑर्डर ({item}) के बारे में संदेश। हमारे डिलीवरी पार्टनर को आपका पता नहीं मिला। कृपया घर/फ्लैट नंबर, पास का कोई लैंडमार्क और 6 अंकों का पिनकोड भेजिए।",
        "ta": "{greet} உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து செய்தி. எங்கள் டெலிவரி பார்ட்னரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. தயவுசெய்து வீடு/ஃபிளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடு அனுப்புங்கள்.",
    },
    "open_COD_NOT_READY": {
        "en": "{greet} this is Dellivery about your {brand} order ({item}). The cash amount of Rs {amount} wasn't ready at delivery. You can pay online instead (we'll send a secure payment link), or choose another day for cash delivery. What would you prefer?",
        "hinglish": "{greet} Dellivery se aapke {brand} order ({item}) ke baare mein. Delivery ke time Rs {amount} cash ready nahi tha. Aap online pay kar sakte hain (hum secure payment link bhejenge), ya cash delivery ke liye koi aur din chun sakte hain. Aap kya prefer karenge?",
        "hi": "{greet} Dellivery की ओर से आपके {brand} ऑर्डर ({item}) के बारे में संदेश। डिलीवरी के समय Rs {amount} नकद तैयार नहीं था। आप ऑनलाइन भुगतान कर सकते हैं (हम सुरक्षित पेमेंट लिंक भेजेंगे), या नकद डिलीवरी के लिए कोई और दिन चुन सकते हैं। आप क्या पसंद करेंगे?",
        "ta": "{greet} உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து செய்தி. டெலிவரியின் போது Rs {amount} பணம் தயாராக இல்லை. நீங்கள் ஆன்லைனில் செலுத்தலாம் (பாதுகாப்பான பேமெண்ட் லிங்க் அனுப்புவோம்), அல்லது பணம் கொடுக்க வேறொரு நாளைத் தேர்வு செய்யலாம். எது வசதி?",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "{greet} this is Dellivery about your {brand} order ({item}). It was refused at the door. Do you still want it? If yes, tell me a day (within 3 days, not Sunday) and slot and we'll try again. If not, we'll send it back to the seller.",
        "hinglish": "{greet} Dellivery se aapke {brand} order ({item}) ke baare mein. Darwaze par order refuse ho gaya tha. Kya aapko ab bhi chahiye? Agar haan, toh din (3 din ke andar, Sunday nahi) aur slot bataiye, hum dobara try karenge. Agar nahi, toh hum seller ko wapas bhej denge.",
        "hi": "{greet} Dellivery की ओर से आपके {brand} ऑर्डर ({item}) के बारे में संदेश। दरवाज़े पर ऑर्डर लेने से मना कर दिया गया था। क्या आपको अब भी यह चाहिए? अगर हाँ, तो दिन (3 दिनों में, रविवार नहीं) और समय बताइए, हम दोबारा कोशिश करेंगे। अगर नहीं, तो हम इसे विक्रेता को वापस भेज देंगे।",
        "ta": "{greet} உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து செய்தி. வாசலில் ஆர்டர் மறுக்கப்பட்டது. உங்களுக்கு இது இன்னும் வேண்டுமா? வேண்டுமெனில் நாள் (3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம் சொல்லுங்கள், மீண்டும் முயற்சிப்போம். வேண்டாமெனில் விற்பனையாளருக்குத் திருப்பி அனுப்புவோம்.",
    },
    # ------------------------------------------------------------------ short re-prompts per reason
    "prompt_CUSTOMER_NOT_REACHABLE": {
        "en": "Which day and slot (morning, afternoon or evening) should we re-deliver?",
        "hinglish": "Kaunse din aur slot (subah, dopahar ya shaam) par dobara delivery karein?",
        "hi": "किस दिन और समय (सुबह, दोपहर या शाम) पर दोबारा डिलीवरी करें?",
        "ta": "எந்த நாள் மற்றும் நேரத்தில் (காலை, மதியம் அல்லது மாலை) மீண்டும் டெலிவரி செய்யலாம்?",
    },
    "prompt_ADDRESS_ISSUE": {
        "en": "Could you share the correct address with a landmark and the 6-digit pincode?",
        "hinglish": "Kya aap sahi address, landmark aur 6 digit ka pincode bhej sakte hain?",
        "hi": "क्या आप सही पता, लैंडमार्क और 6 अंकों का पिनकोड भेज सकते हैं?",
        "ta": "சரியான முகவரி, அடையாளம் மற்றும் 6 இலக்க பின்கோடு அனுப்ப முடியுமா?",
    },
    "prompt_COD_NOT_READY": {
        "en": "Would you like to pay online, or choose another day for delivery?",
        "hinglish": "Kya aap online pay karna chahenge, ya delivery ke liye koi aur din chunenge?",
        "hi": "क्या आप ऑनलाइन भुगतान करना चाहेंगे, या डिलीवरी के लिए कोई और दिन चुनेंगे?",
        "ta": "ஆன்லைனில் செலுத்த விரும்புகிறீர்களா, அல்லது டெலிவரிக்கு வேறு நாளைத் தேர்வு செய்கிறீர்களா?",
    },
    "prompt_CUSTOMER_REFUSED": {
        "en": "Would you like us to try delivering again, or should we return the order to the seller?",
        "hinglish": "Kya hum dobara delivery try karein, ya order seller ko wapas bhej dein?",
        "hi": "क्या हम दोबारा डिलीवरी की कोशिश करें, या ऑर्डर विक्रेता को वापस भेज दें?",
        "ta": "மீண்டும் டெலிவரி முயற்சிக்கலாமா, அல்லது ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பலாமா?",
    },
    "reminder": {
        "en": "{greet} a gentle reminder about your {brand} order. {prompt}",
        "hinglish": "{greet} aapke {brand} order ke baare mein ek chhota sa reminder. {prompt}",
        "hi": "{greet} आपके {brand} ऑर्डर के बारे में एक छोटा सा अनुस्मारक। {prompt}",
        "ta": "{greet} உங்கள் {brand} ஆர்டர் குறித்த ஒரு சிறிய நினைவூட்டல். {prompt}",
    },
    # ------------------------------------------------------------------ re-attempt flow
    "ask_date": {
        "en": "Which day works for you? I can book today up to 3 days ahead (not Sunday).",
        "hinglish": "Aapko kaunsa din theek rahega? Main aaj se agle 3 din tak book kar sakta hoon (Sunday nahi).",
        "hi": "आपको कौन सा दिन ठीक रहेगा? मैं आज से अगले 3 दिनों तक बुक कर सकता हूँ (रविवार नहीं)।",
        "ta": "எந்த நாள் உங்களுக்கு ஏற்றது? இன்று முதல் 3 நாட்கள் வரை (ஞாயிறு தவிர) பதிவு செய்ய முடியும்.",
    },
    "ask_slot": {
        "en": "Got it, {date}. Which time slot: morning, afternoon or evening?",
        "hinglish": "Theek hai, {date}. Kaunsa slot: subah, dopahar ya shaam?",
        "hi": "ठीक है, {date}। कौन सा समय: सुबह, दोपहर या शाम?",
        "ta": "சரி, {date}. எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "confirm_reattempt": {
        "en": "Just to confirm: I'll ask the courier to re-attempt delivery on {date}, {slot}. Reply YES to confirm.",
        "hinglish": "Confirm kar lein: main courier se {date}, {slot} ko dobara delivery attempt karwaunga. Confirm karne ke liye YES (haan) likhiye.",
        "hi": "पुष्टि के लिए: मैं कूरियर से {date}, {slot} को दोबारा डिलीवरी करवाऊँगा। पुष्टि के लिए हाँ लिखिए।",
        "ta": "உறுதிப்படுத்த: {date}, {slot} அன்று மீண்டும் டெலிவரி செய்ய கூரியரிடம் கேட்கிறேன். உறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும்.",
    },
    "sunday_adjusted": {
        "en": "We don't deliver on Sundays, so the nearest option is {date}, {slot}. Shall I book that? Reply YES to confirm.",
        "hinglish": "Sunday ko delivery nahi hoti, isliye sabse paas ka option {date}, {slot} hai. Kya main wahi book kar doon? Confirm karne ke liye YES (haan) likhiye.",
        "hi": "रविवार को डिलीवरी नहीं होती, इसलिए सबसे नज़दीकी विकल्प {date}, {slot} है। क्या मैं वही बुक कर दूँ? पुष्टि के लिए हाँ लिखिए।",
        "ta": "ஞாயிறன்று டெலிவரி இல்லை, எனவே அருகிலுள்ள வாய்ப்பு {date}, {slot}. அதைப் பதிவு செய்யவா? உறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும்.",
    },
    "out_of_range": {
        "en": "Re-attempts can be booked from today up to 3 days ahead (not Sunday). Which day within that window works for you?",
        "hinglish": "Dobara delivery aaj se agle 3 din ke andar hi book ho sakti hai (Sunday nahi). Is beech mein kaunsa din theek rahega?",
        "hi": "दोबारा डिलीवरी आज से अगले 3 दिनों के भीतर ही बुक हो सकती है (रविवार नहीं)। इस बीच कौन सा दिन ठीक रहेगा?",
        "ta": "மீண்டும் டெலிவரியை இன்று முதல் 3 நாட்களுக்குள் மட்டுமே (ஞாயிறு தவிர) பதிவு செய்ய முடியும். அதற்குள் எந்த நாள் ஏற்றது?",
    },
    "slot_passed": {
        "en": "That slot has already passed for today. Please choose a later slot or another day.",
        "hinglish": "Aaj ka woh slot nikal chuka hai. Please baad ka slot ya koi aur din chuniye.",
        "hi": "आज का वह समय निकल चुका है। कृपया बाद का समय या कोई और दिन चुनिए।",
        "ta": "இன்றைய அந்த நேரம் முடிந்துவிட்டது. தயவுசெய்து பிந்தைய நேரம் அல்லது வேறு நாளைத் தேர்வு செய்யுங்கள்.",
    },
    "reattempt_done": {
        "en": "Done! Re-attempt booked for {date}, {slot}. Please keep your phone on and be available. Thank you!",
        "hinglish": "Ho gaya! {date}, {slot} ke liye dobara delivery book ho gayi hai. Please phone on rakhiye aur available rahiye. Dhanyavaad!",
        "hi": "हो गया! {date}, {slot} के लिए दोबारा डिलीवरी बुक हो गई है। कृपया फ़ोन चालू रखिए और उपलब्ध रहिए। धन्यवाद!",
        "ta": "முடிந்தது! {date}, {slot} அன்று மீண்டும் டெலிவரி பதிவு செய்யப்பட்டது. தயவுசெய்து போனை ஆன் செய்து வைத்திருங்கள். நன்றி!",
    },
    # ------------------------------------------------------------------ address flow
    "ask_address": {
        "en": "Please send the correct address: house/flat number and street, a nearby landmark and the 6-digit pincode.",
        "hinglish": "Please sahi address bhejiye: ghar/flat number aur street, paas ka landmark aur 6 digit ka pincode.",
        "hi": "कृपया सही पता भेजिए: घर/फ्लैट नंबर और गली, पास का लैंडमार्क और 6 अंकों का पिनकोड।",
        "ta": "தயவுசெய்து சரியான முகவரி அனுப்புங்கள்: வீடு/ஃபிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடு.",
    },
    "ask_missing": {
        "en": "Thanks! I still need: {missing}. Please send that.",
        "hinglish": "Shukriya! Mujhe abhi bhi chahiye: {missing}. Please bhejiye.",
        "hi": "धन्यवाद! मुझे अभी भी चाहिए: {missing}। कृपया भेजिए।",
        "ta": "நன்றி! எனக்கு இன்னும் தேவை: {missing}. தயவுசெய்து அனுப்புங்கள்.",
    },
    "bad_pincode": {
        "en": "The pincode {pin} doesn't look right: Indian pincodes have exactly 6 digits. Could you send the correct pincode?",
        "hinglish": "Pincode {pin} sahi nahi lag raha: Indian pincode mein exactly 6 digit hote hain. Kya aap sahi pincode bhej sakte hain?",
        "hi": "पिनकोड {pin} सही नहीं लग रहा: भारतीय पिनकोड में ठीक 6 अंक होते हैं। क्या आप सही पिनकोड भेज सकते हैं?",
        "ta": "பின்கோடு {pin} சரியாகத் தெரியவில்லை: இந்திய பின்கோடு சரியாக 6 இலக்கங்கள் கொண்டது. சரியான பின்கோடு அனுப்ப முடியுமா?",
    },
    "unserviceable": {
        "en": "Sorry, we can't deliver to pincode {pin}. Please double-check it and send another pincode, or reply RETURN to send the order back to the seller.",
        "hinglish": "Sorry, hum pincode {pin} par delivery nahi kar sakte. Please ek baar check karke dusra pincode bhejiye, ya order seller ko wapas bhejne ke liye RETURN likhiye.",
        "hi": "क्षमा कीजिए, हम पिनकोड {pin} पर डिलीवरी नहीं कर सकते। कृपया दोबारा जाँचकर दूसरा पिनकोड भेजिए, या ऑर्डर विक्रेता को वापस भेजने के लिए RETURN लिखिए।",
        "ta": "மன்னிக்கவும், பின்கோடு {pin}-க்கு எங்களால் டெலிவரி செய்ய முடியாது. தயவுசெய்து சரிபார்த்து வேறு பின்கோடு அனுப்புங்கள், அல்லது ஆர்டரை விற்பனையாளருக்குத் திருப்ப RETURN என்று எழுதுங்கள்.",
    },
    "confirm_address": {
        "en": "Please confirm the new address:\n{line1}\nLandmark: {landmark}\n{city} - {pin}\nReply YES to confirm.",
        "hinglish": "Naya address confirm kijiye:\n{line1}\nLandmark: {landmark}\n{city} - {pin}\nConfirm karne ke liye YES (haan) likhiye.",
        "hi": "कृपया नया पता पुष्ट कीजिए:\n{line1}\nलैंडमार्क: {landmark}\n{city} - {pin}\nपुष्टि के लिए हाँ लिखिए।",
        "ta": "புதிய முகவரியை உறுதிப்படுத்தவும்:\n{line1}\nஅடையாளம்: {landmark}\n{city} - {pin}\nஉறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும்.",
    },
    "address_done": {
        "en": "Thank you! Your address has been updated and the courier will use it on the next attempt. If you want a particular day and slot, just tell me.",
        "hinglish": "Shukriya! Aapka address update ho gaya hai aur courier agle attempt mein yahi use karega. Agar koi khaas din aur slot chahiye toh bata dijiye.",
        "hi": "धन्यवाद! आपका पता अपडेट हो गया है और कूरियर अगली कोशिश में इसी का उपयोग करेगा। अगर कोई खास दिन और समय चाहिए तो बता दीजिए।",
        "ta": "நன்றி! உங்கள் முகவரி புதுப்பிக்கப்பட்டது, அடுத்த முயற்சியில் கூரியர் இதைப் பயன்படுத்தும். குறிப்பிட்ட நாள் மற்றும் நேரம் வேண்டுமெனில் சொல்லுங்கள்.",
    },
    # ------------------------------------------------------------------ prepaid
    "confirm_prepaid": {
        "en": "I can switch your order to prepaid. Dellivery will send you a secure payment link. Reply YES to confirm.",
        "hinglish": "Main aapka order prepaid mein badal sakta hoon. Dellivery aapko secure payment link bhejega. Confirm karne ke liye YES (haan) likhiye.",
        "hi": "मैं आपका ऑर्डर प्रीपेड में बदल सकता हूँ। Dellivery आपको सुरक्षित पेमेंट लिंक भेजेगा। पुष्टि के लिए हाँ लिखिए।",
        "ta": "உங்கள் ஆர்டரை ப்ரீபெய்டாக மாற்ற முடியும். Dellivery பாதுகாப்பான பேமெண்ட் லிங்க் அனுப்பும். உறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும்.",
    },
    "prepaid_done": {
        "en": "Done! Your order is now set to prepaid and the payment link will reach you shortly. Delivery goes ahead once you've paid. If you'd like a particular day and slot, tell me.",
        "hinglish": "Ho gaya! Aapka order ab prepaid hai aur payment link jaldi hi aapko mil jayega. Payment ke baad delivery hogi. Koi khaas din aur slot chahiye toh bata dijiye.",
        "hi": "हो गया! आपका ऑर्डर अब प्रीपेड है और पेमेंट लिंक जल्द ही आपको मिल जाएगा। भुगतान के बाद डिलीवरी होगी। कोई खास दिन और समय चाहिए तो बता दीजिए।",
        "ta": "முடிந்தது! உங்கள் ஆர்டர் இப்போது ப்ரீபெய்டாக மாற்றப்பட்டது, பேமெண்ட் லிங்க் விரைவில் வரும். பணம் செலுத்திய பிறகு டெலிவரி நடக்கும். குறிப்பிட்ட நாள் மற்றும் நேரம் வேண்டுமெனில் சொல்லுங்கள்.",
    },
    "action_not_allowed": {
        "en": "I'm not able to do that for this order. I can arrange another delivery attempt, or return the order to the seller. Which would you prefer?",
        "hinglish": "Main is order ke liye yeh nahi kar sakta. Main dobara delivery attempt karwa sakta hoon, ya order seller ko wapas bhej sakta hoon. Aap kya chahenge?",
        "hi": "मैं इस ऑर्डर के लिए यह नहीं कर सकता। मैं दोबारा डिलीवरी करवा सकता हूँ, या ऑर्डर विक्रेता को वापस भेज सकता हूँ। आप क्या चाहेंगे?",
        "ta": "இந்த ஆர்டருக்கு என்னால் அதைச் செய்ய முடியாது. மீண்டும் டெலிவரி ஏற்பாடு செய்யலாம், அல்லது ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    # ------------------------------------------------------------------ return (RTO)
    "confirm_rto": {
        "en": "Understood, I won't push. Shall I send the order back to the seller? Reply YES to confirm, or tell me a day if you'd like another delivery attempt instead.",
        "hinglish": "Samajh gaya, main zor nahi dunga. Kya main order seller ko wapas bhej doon? Confirm karne ke liye YES (haan) likhiye, ya dobara delivery ke liye koi din bataiye.",
        "hi": "समझ गया, मैं ज़ोर नहीं दूँगा। क्या मैं ऑर्डर विक्रेता को वापस भेज दूँ? पुष्टि के लिए हाँ लिखिए, या दोबारा डिलीवरी के लिए कोई दिन बताइए।",
        "ta": "புரிந்தது, வற்புறுத்த மாட்டேன். ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பவா? உறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும், அல்லது மீண்டும் டெலிவரிக்கு ஒரு நாள் சொல்லுங்கள்.",
    },
    "rto_done": {
        "en": "Okay, I've marked the order to be returned to the seller. Sorry for the inconvenience, and thank you for your time.",
        "hinglish": "Theek hai, maine order ko seller ko wapas bhejne ke liye mark kar diya hai. Takleef ke liye maafi, aur aapke samay ke liye shukriya.",
        "hi": "ठीक है, मैंने ऑर्डर को विक्रेता को वापस भेजने के लिए चिह्नित कर दिया है। असुविधा के लिए क्षमा, और आपके समय के लिए धन्यवाद।",
        "ta": "சரி, ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்ப குறித்துவிட்டேன். சிரமத்திற்கு மன்னிக்கவும், உங்கள் நேரத்திற்கு நன்றி.",
    },
    # ------------------------------------------------------------------ safety / edge cases
    "optout_done": {
        "en": "Understood. You've been opted out and we won't message you again. Sorry for the trouble.",
        "hinglish": "Samajh gaya. Aapko opt-out kar diya gaya hai, ab hum aapko message nahi karenge. Takleef ke liye maafi.",
        "hi": "समझ गया। आपको ऑप्ट-आउट कर दिया गया है, अब हम आपको संदेश नहीं भेजेंगे। असुविधा के लिए क्षमा।",
        "ta": "புரிந்தது. நீங்கள் விலக்கப்பட்டுவிட்டீர்கள், இனி உங்களுக்கு செய்தி அனுப்ப மாட்டோம். சிரமத்திற்கு மன்னிக்கவும்.",
    },
    "abuse_close": {
        "en": "I'm sorry for the trouble. I'll stop here. If you need help with your order, our ops team is available at {ops}.",
        "hinglish": "Takleef ke liye maafi. Main yahin rukta hoon. Order mein madad chahiye toh hamari ops team {ops} par available hai.",
        "hi": "असुविधा के लिए क्षमा। मैं यहीं रुकता हूँ। ऑर्डर में मदद चाहिए तो हमारी ऑप्स टीम {ops} पर उपलब्ध है।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இத்துடன் நிறுத்திக் கொள்கிறேன். ஆர்டருக்கு உதவி தேவைப்பட்டால் எங்கள் ஆப்ஸ் குழு {ops} இல் கிடைக்கும்.",
    },
    "redirect": {
        "en": "I can only help with your {brand} delivery, so I can't help with that. {prompt}",
        "hinglish": "Main sirf aapki {brand} delivery mein madad kar sakta hoon, isliye us baare mein nahi bata sakta. {prompt}",
        "hi": "मैं केवल आपकी {brand} डिलीवरी में मदद कर सकता हूँ, इसलिए इस बारे में नहीं बता सकता। {prompt}",
        "ta": "உங்கள் {brand} டெலிவரி தொடர்பாக மட்டுமே என்னால் உதவ முடியும், எனவே அதைப் பற்றி உதவ இயலாது. {prompt}",
    },
    "no_promise": {
        "en": "I understand. I can't change the price or make any offers from my side. What I can do is arrange another delivery attempt, or return the order to the seller. Which would you prefer?",
        "hinglish": "Main samajhta hoon. Main price nahi badal sakta aur apni taraf se koi offer nahi de sakta. Main dobara delivery attempt karwa sakta hoon, ya order seller ko wapas bhej sakta hoon. Aap kya chahenge?",
        "hi": "मैं समझता हूँ। मैं कीमत नहीं बदल सकता और अपनी ओर से कोई ऑफ़र नहीं दे सकता। मैं दोबारा डिलीवरी करवा सकता हूँ, या ऑर्डर विक्रेता को वापस भेज सकता हूँ। आप क्या चाहेंगे?",
        "ta": "புரிகிறது. என்னால் விலையை மாற்றவோ எந்த சலுகையும் வழங்கவோ முடியாது. மீண்டும் டெலிவரி ஏற்பாடு செய்யலாம், அல்லது ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    "clarify": {
        "en": "Sorry, I didn't quite get that. {prompt}",
        "hinglish": "Sorry, main samajh nahi paaya. {prompt}",
        "hi": "क्षमा कीजिए, मैं समझ नहीं पाया। {prompt}",
        "ta": "மன்னிக்கவும், எனக்குப் புரியவில்லை. {prompt}",
    },
    "handoff": {
        "en": "I'm connecting you with our ops team, who will help you shortly. Thank you for your patience.",
        "hinglish": "Main aapko hamari ops team se connect kar raha hoon, woh jaldi aapki madad karenge. Dhairya ke liye shukriya.",
        "hi": "मैं आपको हमारी ऑप्स टीम से जोड़ रहा हूँ, वे जल्द ही आपकी मदद करेंगे। धैर्य के लिए धन्यवाद।",
        "ta": "உங்களை எங்கள் ஆப்ஸ் குழுவுடன் இணைக்கிறேன், அவர்கள் விரைவில் உதவுவார்கள். பொறுமைக்கு நன்றி.",
    },
    "write_failed": {
        "en": "I couldn't save that just now. Our ops team will confirm it with you shortly. Sorry for the wait.",
        "hinglish": "Main abhi isse save nahi kar paaya. Hamari ops team jaldi aapse confirm karegi. Intezaar ke liye maafi.",
        "hi": "मैं अभी इसे सेव नहीं कर पाया। हमारी ऑप्स टीम जल्द ही आपसे पुष्टि करेगी। इंतज़ार के लिए क्षमा।",
        "ta": "இப்போது என்னால் இதைச் சேமிக்க முடியவில்லை. எங்கள் ஆப்ஸ் குழு விரைவில் உங்களிடம் உறுதிப்படுத்தும். காத்திருப்புக்கு மன்னிக்கவும்.",
    },
    "write_recovered": {
        "en": "Update: your request is now confirmed on our side. Thank you for your patience!",
        "hinglish": "Update: aapki request ab hamare system mein confirm ho gayi hai. Dhairya ke liye shukriya!",
        "hi": "अपडेट: आपका अनुरोध अब हमारे सिस्टम में पुष्ट हो गया है। धैर्य के लिए धन्यवाद!",
        "ta": "புதுப்பிப்பு: உங்கள் கோரிக்கை இப்போது எங்கள் அமைப்பில் உறுதிசெய்யப்பட்டது. பொறுமைக்கு நன்றி!",
    },
    "already_done": {
        "en": "You're all set! If you need anything else about this order, just tell me.",
        "hinglish": "Sab set hai! Is order ke baare mein kuch aur chahiye toh bata dijiye.",
        "hi": "सब तय हो गया है! इस ऑर्डर के बारे में कुछ और चाहिए तो बता दीजिए।",
        "ta": "எல்லாம் தயார்! இந்த ஆர்டர் பற்றி வேறு ஏதேனும் வேண்டுமெனில் சொல்லுங்கள்.",
    },
    "thanks": {
        "en": "You're welcome! Have a great day.",
        "hinglish": "Aapka swagat hai! Aapka din accha rahe.",
        "hi": "आपका स्वागत है! आपका दिन शुभ हो।",
        "ta": "வரவேற்கிறேன்! இனிய நாளாக அமையட்டும்.",
    },
}


def fmt_date(d: date) -> str:
    return f"{WEEKDAY[d.weekday()]} {d.day} {MONTH[d.month - 1]}"


def render(key: str, lang: str, **kw) -> str:
    lang = lang if lang in LANGS else "en"
    tpl = T[key][lang]
    return tpl.format(**kw)
