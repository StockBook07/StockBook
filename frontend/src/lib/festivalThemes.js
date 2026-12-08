// Colours for each kind of festival (banner in the app and the greeting picture)
export const THEMES = {
  diwali: { from: "#3B0D2E", to: "#8A2A12", text: "#FFF4DE", accent: "#FFC75A", deco: "diya" },
  holi: { from: "#FFF1F7", to: "#FFF7D6", text: "#4A1D5C", accent: "#E0368A", deco: "colours", light: true },
  national: { from: "#FF9933", via: "#FFFFFF", to: "#138808", text: "#0B2E59", accent: "#0B3D91", deco: "chakra", light: true },
  krishna: { from: "#0B3C5D", to: "#13807A", text: "#F3FBFF", accent: "#FFD166", deco: "flute" },
  shiva: { from: "#16213E", to: "#3C4F76", text: "#EEF3FF", accent: "#B8C7FF", deco: "moon" },
  christmas: { from: "#7A1E1E", to: "#1E5631", text: "#FFF8F0", accent: "#FFD66B", deco: "stars" },
  gita: { from: "#FFF2DC", to: "#F6C47A", text: "#5A2E06", accent: "#C25E00", deco: "lotus", light: true },
  health: { from: "#14998A", to: "#0A4F49", text: "#FFFFFF", accent: "#A7F3E4", deco: "plus" },
  harvest: { from: "#FFF3C4", to: "#FFB347", text: "#5A3200", accent: "#D9480F", deco: "kites", light: true },
  eid: { from: "#0E3B43", to: "#1F6F78", text: "#F2FFFD", accent: "#FFD27A", deco: "moon" },
  new: { from: "#1A1446", to: "#5B2A86", text: "#FFFFFF", accent: "#FFD27A", deco: "stars" },
  festive: { from: "#FFE3E3", to: "#FFD39A", text: "#5A1A1A", accent: "#D6336C", deco: "confetti", light: true },
};
export const themeOf = (name) => THEMES[name] || THEMES.festive;
export const THEME_NAMES = Object.keys(THEMES);
