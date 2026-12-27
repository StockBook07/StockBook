import React from "react";
import App from "@/App";
import { PAGES, reopenWrongPage } from "@/lib/pages";
import { startApp } from "@/lib/start";

if (!reopenWrongPage(PAGES)) startApp(<App />);
