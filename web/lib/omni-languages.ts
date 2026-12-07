/** Omni speech language catalogue. Source: Alibaba Cloud Model Studio omni-voice-list,
 * checked 11 October 2026; speech generation language support is vendor documented,
 * and ID/EN are the locales with project acceptance evidence. */
export type RegionId =
  | "latinAmerica"
  | "northAmerica"
  | "westernEurope"
  | "easternEurope"
  | "asiaPacific"
  | "india"
  | "brazil"
  | "korea"
  | "japan"
  | "china"
  | "middleEast";

export type RegionIdWithAll = RegionId | "all";

export type Language = {
  slug: string;
  displayNameEn: string;
  displayNameId: string;
  nativeName: string;
    iso: string;
  flag: string;
  regions: RegionId[];
};

export const OMNI_LANGUAGES: Language[] = [
  { slug: "chinese", displayNameEn: "Mandarin Chinese", displayNameId: "Mandarin", nativeName: "中文", iso: "zh", flag: "🇨🇳", regions: ["china", "asiaPacific"] },
  { slug: "english", displayNameEn: "English", displayNameId: "Inggris", nativeName: "English", iso: "en", flag: "🇺🇸", regions: ["northAmerica", "westernEurope", "asiaPacific"] },
  { slug: "spanish", displayNameEn: "Spanish", displayNameId: "Spanyol", nativeName: "Español", iso: "es", flag: "🇪🇸", regions: ["latinAmerica", "westernEurope"] },
  { slug: "french", displayNameEn: "French", displayNameId: "Prancis", nativeName: "Français", iso: "fr", flag: "🇫🇷", regions: ["westernEurope"] },
  { slug: "russian", displayNameEn: "Russian", displayNameId: "Rusia", nativeName: "Русский", iso: "ru", flag: "🇷🇺", regions: ["easternEurope"] },
  { slug: "german", displayNameEn: "German", displayNameId: "Jerman", nativeName: "Deutsch", iso: "de", flag: "🇩🇪", regions: ["westernEurope"] },
  { slug: "portuguese", displayNameEn: "Portuguese", displayNameId: "Portugis", nativeName: "Português", iso: "pt", flag: "🇵🇹", regions: ["latinAmerica", "westernEurope", "brazil"] },
  { slug: "arabic", displayNameEn: "Arabic", displayNameId: "Arab", nativeName: "العربية", iso: "ar", flag: "🇸🇦", regions: ["middleEast"] },
  { slug: "italian", displayNameEn: "Italian", displayNameId: "Italia", nativeName: "Italiano", iso: "it", flag: "🇮🇹", regions: ["westernEurope"] },
  { slug: "japanese", displayNameEn: "Japanese", displayNameId: "Jepang", nativeName: "日本語", iso: "ja", flag: "🇯🇵", regions: ["japan"] },
  { slug: "korean", displayNameEn: "Korean", displayNameId: "Korea", nativeName: "한국어", iso: "ko", flag: "🇰🇷", regions: ["korea"] },
  { slug: "indonesian", displayNameEn: "Indonesian", displayNameId: "Indonesia", nativeName: "Bahasa Indonesia", iso: "id", flag: "🇮🇩", regions: ["asiaPacific"] },
  { slug: "vietnamese", displayNameEn: "Vietnamese", displayNameId: "Vietnam", nativeName: "Tiếng Việt", iso: "vi", flag: "🇻🇳", regions: ["asiaPacific"] },
  { slug: "turkish", displayNameEn: "Turkish", displayNameId: "Turki", nativeName: "Türkçe", iso: "tr", flag: "🇹🇷", regions: ["middleEast", "easternEurope"] },
  { slug: "dutch", displayNameEn: "Dutch", displayNameId: "Belanda", nativeName: "Nederlands", iso: "nl", flag: "🇳🇱", regions: ["westernEurope"] },
  { slug: "thai", displayNameEn: "Thai", displayNameId: "Thailand", nativeName: "ไทย", iso: "th", flag: "🇹🇭", regions: ["asiaPacific"] },
  { slug: "polish", displayNameEn: "Polish", displayNameId: "Polandia", nativeName: "Polski", iso: "pl", flag: "🇵🇱", regions: ["easternEurope"] },
  { slug: "czech", displayNameEn: "Czech", displayNameId: "Ceko", nativeName: "Čeština", iso: "cs", flag: "🇨🇿", regions: ["easternEurope"] },
  { slug: "finnish", displayNameEn: "Finnish", displayNameId: "Finlandia", nativeName: "Suomi", iso: "fi", flag: "🇫🇮", regions: ["easternEurope"] },
  { slug: "hindi", displayNameEn: "Hindi", displayNameId: "Hindi", nativeName: "हिन्दी", iso: "hi", flag: "🇮🇳", regions: ["india"] },
  { slug: "danish", displayNameEn: "Danish", displayNameId: "Denmark", nativeName: "Dansk", iso: "da", flag: "🇩🇰", regions: ["westernEurope"] },
  { slug: "hebrew", displayNameEn: "Hebrew", displayNameId: "Ibrani", nativeName: "עברית", iso: "he", flag: "🇮🇱", regions: ["middleEast"] },
  { slug: "malay", displayNameEn: "Malay", displayNameId: "Melayu", nativeName: "Bahasa Melayu", iso: "ms", flag: "🇲🇾", regions: ["asiaPacific"] },
  { slug: "persian", displayNameEn: "Persian", displayNameId: "Persia", nativeName: "فارسی", iso: "fa", flag: "🇮🇷", regions: ["middleEast"] },
  { slug: "swedish", displayNameEn: "Swedish", displayNameId: "Swedia", nativeName: "Svenska", iso: "sv", flag: "🇸🇪", regions: ["westernEurope"] },
  { slug: "tagalog", displayNameEn: "Tagalog", displayNameId: "Tagalog", nativeName: "Tagalog", iso: "fil", flag: "🇵🇭", regions: ["asiaPacific"] },
  { slug: "norwegian", displayNameEn: "Norwegian Bokmål", displayNameId: "Norwegia Bokmål", nativeName: "Norsk Bokmål", iso: "nb", flag: "🇳🇴", regions: ["westernEurope"] },
  { slug: "urdu", displayNameEn: "Urdu", displayNameId: "Urdu", nativeName: "اردو", iso: "ur", flag: "🇵🇰", regions: ["india"] },
  { slug: "icelandic", displayNameEn: "Icelandic", displayNameId: "Islandia", nativeName: "Íslenska", iso: "is", flag: "🇮🇸", regions: ["westernEurope"] },
];
