/* yarn build: makes both apps into build/ (copy the whole folder to backend/static).
 *   build/          the shop app
 *   build/master/   the page, icons and manifest of Stockbook Master, the server owner's own app
 *   build/static/   the scripts, styles and fonts of both (their names are made from their content, so they never clash)
 * No source maps: they would give every shop the readable code. The build stops if anything in the
 * shop app names the owner's app. */
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const out = path.join(root, "build");
const masterOut = path.join(root, "node_modules/.cache/build-master");
const NAMES = /stockbook\s*-?master|sb master|x-master|master_token|["'`/]master(?=["'`/\-?])/i;

function build(app, dir) {
  return new Promise((resolve, reject) => {
    const craco = path.join(root, "node_modules/@craco/craco/dist/bin/craco.js");
    const p = spawn(process.execPath, [craco, "build"], {
      cwd: root, stdio: "inherit",
      env: { ...process.env, STOCKBOOK_APP: app, BUILD_PATH: dir, GENERATE_SOURCEMAP: "false" },
    });
    p.on("exit", (code) => (code === 0 ? resolve() : reject(new Error(`The ${app} build failed`))));
  });
}

const files = (dir) => fs.readdirSync(dir, { withFileTypes: true })
  .flatMap((f) => (f.isDirectory() ? files(path.join(dir, f.name)) : [path.join(dir, f.name)]));

(async () => {
  await Promise.all([build("shop", out), build("master", masterOut)]);
  const named = files(out).filter((f) => NAMES.test(path.relative(out, f)) || (/\.(js|css|html|json|txt)$/.test(f) && NAMES.test(fs.readFileSync(f, "utf8"))));
  if (named.length) throw new Error(`The shop app names the owner's app in: ${named.map((f) => path.relative(out, f)).join(", ")}`);
  if (!fs.readFileSync(path.join(masterOut, "index.html"), "utf8").includes("<title>Stockbook Master</title>")) throw new Error("The master build has the wrong page");
  fs.cpSync(path.join(masterOut, "static"), path.join(out, "static"), { recursive: true });
  fs.cpSync(path.join(root, "master-public"), path.join(out, "master"), { recursive: true });
  fs.copyFileSync(path.join(masterOut, "index.html"), path.join(out, "master/index.html"));
  console.log("Both apps are in build/. The shop app does not mention the owner's app.");
})().catch((err) => { console.error(err.message); process.exit(1); });
