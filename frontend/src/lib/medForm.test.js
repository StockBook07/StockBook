import FORMS from "./medForms.json";
import { compose, oneForm, splitName } from "./medForm";

const read = (p) => JSON.parse(require("fs").readFileSync(require("path").join(__dirname, "../../../backend", p), "utf8"));

test("names are split the same way as on the server", () => {
  for (const [name, title, form, pack, sure] of read("tests/med_form_cases.json")) expect([name, splitName(name)]).toEqual([name, { title, form, pack, sure }]);
  expect(FORMS).toEqual(read("med_forms.json"));
});

test("the Form box: capitals, one way of writing", () => {
  expect(oneForm("tab")).toBe("TAB");
  expect(oneForm(" tablets. ")).toBe("TAB");
  expect(oneForm("gummies")).toBe("GUMMIES");
  expect(compose("DOLO 650", "TAB")).toBe("DOLO 650 TAB");
  expect(compose("DOLO 650", "")).toBe("DOLO 650");
});
