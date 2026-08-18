import { execSync } from 'node:child_process'

const ports = [3001, 5173, 5174]

function killPort(port) {
  try {
    const out = execSync(`netstat -ano | findstr ":${port}" | findstr LISTENING`, {
      encoding: 'utf8',
      stdio: ['pipe', 'pipe', 'ignore'],
    })
    const pids = new Set()
    for (const line of out.split(/\r?\n/)) {
      const parts = line.trim().split(/\s+/)
      const pid = parts[parts.length - 1]
      if (pid && /^\d+$/.test(pid) && pid !== '0') pids.add(pid)
    }
    for (const pid of pids) {
      try {
        execSync(`taskkill /PID ${pid} /F`, { stdio: 'ignore' })
        console.log(`Port ${port}: PID ${pid} to‘xtatildi`)
      } catch {
        // already gone
      }
    }
  } catch {
    // nothing listening
  }
}

for (const port of ports) killPort(port)
console.log('Portlar tozalandi.')
