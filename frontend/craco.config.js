// craco.config.js — build settings for the Stockbook web app
const path = require("path");

// The shop app (src/index.js), or the server owner's own app (src/master.jsx): two builds, see scripts/build.js
const MASTER = process.env.STOCKBOOK_APP === "master";

module.exports = {
  eslint: {
    configure: {
      extends: ["plugin:react-hooks/recommended"],
      rules: {
        "react-hooks/rules-of-hooks": "error",
        "react-hooks/exhaustive-deps": "warn",
      },
    },
  },
  webpack: {
    alias: {
      "@": path.resolve(__dirname, "src"),
    },
    configure: (config) => {
      if (config.cache) config.cache.name = MASTER ? "master" : "shop";
      if (MASTER) {
        config.entry = path.resolve(__dirname, "src/master.jsx");
        const html = config.plugins.find((p) => p.constructor.name === "HtmlWebpackPlugin");
        html.options.template = path.resolve(__dirname, "master-public/index.html");
      }
      return config;
    },
  },
};
