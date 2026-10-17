import { spawn } from 'node:child_process';
const children = [
  spawn('uv', ['run', '--inexact', '--project', 'services/api', 'python', '-m', 'fieldnotes.worker.main'], {stdio: 'inherit'}),
  spawn('uv', ['run', '--inexact', '--project', 'services/api', 'uvicorn', 'fieldnotes.api.main:app', '--host', '127.0.0.1', '--port', '8000', '--reload', '--no-access-log', '--no-proxy-headers'], {stdio: 'inherit'}),
  spawn('bun', ['run', 'dev'], {stdio: 'inherit'}),
];
let stopping = false;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) child.kill('SIGTERM');
  process.exitCode = code;
}
for (const child of children) {
  child.on('error', error => { console.error(error.message); stop(1); });
  child.on('exit', code => stop(code ?? 1));
}
process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());
