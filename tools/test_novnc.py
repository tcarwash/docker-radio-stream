"""Exercise real browser/VNC authentication and keyboard input without RF.

Run: python3 tools/test_novnc.py ghcr.io/tcarwash/radio-stream:base
"""
import subprocess
import sys
import time
import uuid


IMAGE = sys.argv[1] if len(sys.argv) > 1 else 'ghcr.io/tcarwash/radio-stream:base'
PASSWORD = 'test-vnc'  # disposable fixture only; never use for a deployed desktop

JS = r"""
const { chromium } = require('/opt/radio/websdr/node_modules/playwright');
(async () => {
  const browser = await chromium.launch({args:['--no-sandbox']});
  try {
    const page = await browser.newPage();
    const response = await page.goto('http://127.0.0.1:6080/vnc.html');
    if (!response.ok()) throw Error('noVNC page did not load');
    const result = await page.evaluate(async password => {
      const { default: RFB } = await import('/core/rfb.js');
      const connect = (secret) => new Promise((resolve, reject) => {
        const target = document.createElement('div');
        target.style.cssText = 'width:640px;height:480px;position:fixed;top:0;left:0;z-index:9999';
        document.body.appendChild(target);
        const rfb = new RFB(target, 'ws://127.0.0.1:6080/websockify',
                            {credentials:{password:secret}});
        const timer = setTimeout(() => reject(Error('RFB connection timed out')), 15000);
        const finish = (outcome) => {clearTimeout(timer);resolve({rfb,target,outcome})};
        rfb.addEventListener('connect', () => finish('connected'), {once:true});
        rfb.addEventListener('securityfailure', () => finish('rejected'), {once:true});
        rfb.addEventListener('disconnect', () => finish('disconnected'), {once:true});
      });
      const bad = await connect('bad-pass');
      if (bad.outcome === 'connected') throw Error('incorrect password accepted');
      bad.rfb.disconnect(); bad.target.remove();
      const good = await connect(password);
      if (good.outcome !== 'connected') throw Error('correct password rejected: '+good.outcome);
      good.rfb.focus();
      for (const ch of 'novnc') good.rfb.sendKey(ch.charCodeAt(0));
      good.rfb.sendKey(0xff0d, 'Enter');
      await new Promise(r=>setTimeout(r, 500));
      good.rfb.disconnect();
      return 'browser authentication and keyboard events passed';
    }, 'test-vnc');
    console.log(result);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exit(1);});
"""


def docker(*args, **kwargs):
    return subprocess.run(['docker', *args], check=True, capture_output=True,
                          text=True, **kwargs)


def wait_for_desktop(name):
    for _ in range(80):
        logs = docker('logs', name)
        if 'Desktop ready' in logs.stdout:
            return
        if docker('inspect', '--format', '{{.State.Running}}', name).stdout.strip() != 'true':
            raise AssertionError(logs.stdout + logs.stderr)
        time.sleep(.25)
    raise AssertionError('desktop did not become ready: ' + logs.stdout + logs.stderr)


def check(enabled):
    name = 'novnc-smoke-' + uuid.uuid4().hex[:10]
    app = """xterm -geometry 80x24+0+0 -e sh -c 'read line; printf "%s" "$line" > /run/radio/novnc-input; sleep 30'"""
    try:
        docker('run', '-d', '--name', name, '--init', '--network', 'none',
               '--shm-size', '256m', '-e', 'DESKTOP_ONLY=1',
               *(['-e', 'NOVNC_ENABLED=1'] if enabled else []),
               '-e', 'VNC_PASSWORD_FILE=/run/radio/vnc.pass',
               '-e', 'WIDTH=640', '-e', 'HEIGHT=480', '-e', f'APP_COMMAND={app}',
               '--entrypoint', 'sh', IMAGE, '-c',
               f'x11vnc -storepasswd {PASSWORD} /run/radio/vnc.pass >/dev/null 2>&1 && '
               'exec python3 -u /opt/radio/radio.py')
        wait_for_desktop(name)
        if not enabled:
            docker('exec', name, 'python3', '-c',
                   'import socket; s=socket.socket(); assert s.connect_ex(("127.0.0.1",6080)) != 0')
            print('PASS: browser service disabled by default')
            return
        # Wait until the actual app is present before sending input.
        for _ in range(30):
            if 'xterm' in docker('exec', name, 'xwininfo', '-root', '-tree').stdout:
                break
            time.sleep(.2)
        else:
            raise AssertionError('xterm never appeared')
        result = docker('exec', '-i', name, 'node', '-', input=JS, timeout=60)
        print(result.stdout.strip())
        for _ in range(30):
            received = subprocess.run(['docker','exec',name,'cat','/run/radio/novnc-input'],
                                      capture_output=True,text=True)
            if received.returncode == 0 and received.stdout == 'novnc':
                print('PASS: noVNC input received by desktop application')
                return
            time.sleep(.2)
        raise AssertionError('desktop app did not receive keyboard input')
    finally:
        subprocess.run(['docker','rm','-f',name], capture_output=True)


if __name__ == '__main__':
    check(False)
    check(True)
