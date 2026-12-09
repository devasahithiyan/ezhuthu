// Every sentence the "Test this computer" page speaks, Tamil (spoken) and English.
// Keep all spoken wording here so a Tamil speaker can review it in one place.
// testLine is the first piece of the exam's own welcome (P.welcomeGo), so it is already made
// and cached: the check plays exactly the voice the exam plays.
export const CHECK = {
  intro: {
    ta: "இந்தக் கணினியைச் சோதிக்கிறோம். சுமார் ஒரு நிமிடம் ஆகும்.",
    en: "Testing this computer. It takes about a minute.",
  },
  testLine: {
    ta: "எழுத்துக்கு வருக.",
    en: "Welcome to Ezhuthu.",
  },
  sayWord: {
    ta: "இப்போது விஸ்பர் ஃப்ளோ விசையை அழுத்திப் பிடித்தபடி, 'வணக்கம்' என்று சொல்லுங்கள். பிறகு விடுங்கள்.",
    en: "Now hold the Wispr Flow key, say 'Hello', and let go.",
  },
  arrived: {
    ta: "சொல் வந்து சேர்ந்தது.",
    en: "The word arrived.",
  },
  nothing: {
    ta: "எதுவும் வரவில்லை. திரையில் உள்ளதைப் பாருங்கள்.",
    en: "Nothing arrived. Please look at the screen.",
  },
  ready: {
    ta: "சோதனை முடிந்தது. இந்தக் கணினி தேர்வுக்குத் தயார்.",
    en: "The test is finished. This computer is ready for the exam.",
  },
  fix: {
    ta: "சோதனை முடிந்தது. சில விஷயங்களைச் சரிசெய்ய வேண்டும். திரையில் பாருங்கள்.",
    en: "The test is finished. Some things need fixing. Please look at the screen.",
  },
};
