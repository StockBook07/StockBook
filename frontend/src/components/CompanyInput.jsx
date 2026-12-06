import React from "react";
import QtyInput from "./QtyInput";

/**
 * A Company box: its own memory of company names (Medicine Database + every company typed before),
 * suggested as you type; the first letter turns capital on its own. × on a suggestion removes it.
 */
export default function CompanyInput(props) {
  return <QtyInput source="companies" capitalize placeholder="Company" aria-label="Company" {...props} />;
}
