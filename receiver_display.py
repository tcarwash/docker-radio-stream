"""Write and display requested tuning and the WebSDR page's local state."""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import os
import tempfile
from rotation_control import request_skip, request_override
from narration import RX_SOURCE,MIC_SOURCE,muted as source_muted,mute
from pathlib import Path

DEFAULT_STATUS_PATH = '/run/radio/tuning-status.json'


def write_status(status, path=DEFAULT_STATUS_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.tuning-', delete=False) as staging:
        json.dump(status, staging)
        staging.flush()
        os.fsync(staging.fileno())
    os.replace(staging.name, path)


def format_status(status):
    state = status.get('state')
    if state == 'kiwi_handoff':
        return "GLOBAL RX · SWITCHING\n" + str(status.get("next_country") or "Selecting receiver")
    if state in ("kiwi_connecting", "kiwi_requested"):
        freq = float(status["frequency_khz"])/1000
        low,high = status["passband_hz"]
        try: local=datetime.now(ZoneInfo(status["timezone"])).strftime("%H:%M")
        except (KeyError,ValueError): local=""
        left=max(0,int(status["jump_at"]-time.time()))
        next_name=status.get("next_country")
        next_line=f"Next (planned): {next_name} · {status.get('next_grid','')}" if next_name else "Final receiver · session ends"
        return "\n".join([f"GLOBAL RX · {freq:.3f} MHz {status['mode'].upper()} · {high-low:g} Hz",
                           f"{status['country']} · {status['grid']} · {local} local",
                           status["receiver"][:55],next_line,f"In {left//60:02d}:{left%60:02d}"])
    if state == 'idle':
        return 'RX STANDBY\nNo receiver connected'
    if state == 'starting':
        return f"Connecting: {float(status['frequency_khz'])/1000:.3f} MHz USB\n{status.get('receiver', '')}"
    if state == 'external':
        return 'External PulseAudio feed\nFrequency: not reported'
    if state not in ('configured', 'requested', 'commanded', 'confirmed', 'page_state'):
        return 'Frequency status unavailable\nProvider readback: unavailable'

    frequency = float(status['frequency_khz']) / 1000
    mode = str(status.get('mode', '')).upper()
    third = None
    if state == 'page_state':
        first = f'Requested: {frequency:.3f} MHz {mode}'
        page_mode = str(status.get('page_mode', '')).upper()
        mapping = 'inverted mapping; page-local state' if status.get('mode_inverted') else 'direct mapping; page-local state'
        second = f'WebSDR page mode: {page_mode} ({mapping})'
        low, high = status['passband_hz']
        third = f'Page passband: {low:g}..{high:g} Hz'
    elif state == 'confirmed':
        first = f'Legacy WebSDR page state (not RF-verified): {frequency:.3f} MHz {mode}'
        low, high = status['passband_hz']
        second = f'Page passband: {low:g}..{high:g} Hz'
    elif state == 'configured':
        first = f'Configured: {frequency:.3f} MHz {mode}'
        second = 'Provider readback: no active session'
    elif state == 'commanded':
        first = f'Requested: {frequency:.3f} MHz {mode}'
        second = 'Kiwi command sent; readback unavailable'
    else:
        first = f'Requested: {frequency:.3f} MHz {mode}'
        second = 'WebSDR page readback: pending'

    receiver = status.get('receiver')
    return '\n'.join(item for item in (first, second, third,
                                       f'Receiver: {receiver}' if receiver else '') if item)


# All values are receiver status, not independent RF readback.
REGIONS = {
    "africa-middle-east": "AFRICA / MIDDLE EAST",
    "north-america-east": "NORTH AMERICA EAST",
    "north-america-west": "NORTH AMERICA WEST",
    "south-america": "SOUTH AMERICA",
    "east-asia": "EAST ASIA", "south-asia": "SOUTH ASIA",
    "oceania": "OCEANIA", "europe": "EUROPE", "other": "GLOBAL",
}

def display_model(status, now=None):
    now=time.time() if now is None else now
    state=status.get("state","idle")
    global_rx=state.startswith("kiwi_")
    active=state in ("kiwi_requested","page_state","confirmed","commanded")
    connecting=state in ("starting","requested","kiwi_connecting")
    switching=state=="kiwi_handoff"
    waiting=state=="kiwi_waiting"
    external=state=="external"
    if waiting: phase,accent="WAITING","#e7b85f"
    elif switching: phase,accent="SWITCHING","#e7b85f"
    elif connecting: phase,accent="CONNECTING","#e7b85f"
    elif active: phase,accent="LISTENING","#7ce4ba"
    elif external: phase,accent="EXTERNAL AUDIO","#7ce4ba"
    else: phase,accent="STANDBY","#9aaec0"
    hz=round(float(status.get("frequency_khz",0))*1000)
    freq=f"{hz:,}".replace(",",".") if hz else "—.———.———"
    mode=str(status.get("mode","")).upper()
    band=status.get("passband_hz")
    bw=f"{abs(band[1]-band[0])/1000:.1f} kHz" if band else ""
    local=""
    if status.get("timezone"):
        try: local=datetime.fromtimestamp(now,ZoneInfo(status["timezone"])).strftime("%H:%M local")
        except (KeyError,ValueError): pass
    location="  ·  ".join(x for x in (status.get("country"),status.get("grid"),local) if x)
    receiver=status.get("receiver") or ("External PulseAudio feed" if external else "No receiver connected")
    if not location: location="Receiver audio" if external else "Remote receiver" if active or connecting else "Awaiting session"
    nxt=status.get("next_country")
    next_freq=status.get("next_frequency_khz")
    next_label="  ·  ".join(x for x in (nxt,status.get("next_grid"),f"{next_freq:g} kHz" if next_freq is not None else None) if x)
    if switching:
        receiver="Selecting next available receiver"
        location="Receiver handoff"
    end=status.get("jump_at")
    start=status.get("started_at")
    left=max(0,int(end-now+0.999)) if end else 0
    frac=max(0,min(1,left/max(1,end-start))) if end and start else 0
    footer=next_label or ("Session ends" if end else "Waiting for receiver" if switching else "Manual tuning" if active or connecting else "—")
    def hours(seconds):
        minutes=max(0,int(seconds)//60)
        return f"{minutes//60:02d}:{minutes%60:02d}"
    broadcast=""
    bstate=status.get("broadcast_state")
    if bstate=="live" and status.get("broadcast_started_at") is not None:
        broadcast="LIVE "+hours(now-status["broadcast_started_at"])
        if status.get("broadcast_rollover_at") is not None:
            broadcast+="  ·  rollover "+hours(status["broadcast_rollover_at"]-now)
    elif bstate in ("rollover","reconnecting"):
        left_b=max(0,int((status.get("broadcast_resume_at") or now)-now+0.999))
        broadcast=f"STREAM {bstate.upper()}  ·  {left_b//60:02d}:{left_b%60:02d}"
    elif bstate=="waiting":broadcast="STREAM PAUSED · waiting for SDR"
    target=status.get("target_grid")
    if target:
        distance=status.get("distance_km")
        location=f"Target {target}" + (f"  ·  {distance:g} km away" if distance is not None else "")
        if status.get("country"): receiver=f"{status['country']} · {status.get('grid','')} · {receiver}"
    return dict(broadcast=broadcast,phase=phase,accent=accent,header=({"global":"GLOBAL RX","regional":"REGIONAL RX","snr":"SNR RX","round-robin":"ROUND ROBIN","activity":"ACTIVITY RX","random":"RANDOM RX","fixed-grid":"FIXED GRID","manual":"MANUAL RX"}.get(status.get("rotation_strategy"),"GLOBAL RX")) if global_rx else "RECEIVER VFO",
        region=REGIONS.get(status.get("region"),""),frequency=freq,mode=mode,bw=bw,
        location=location,receiver=receiver,next=footer,countdown=f"{left//60:02d}:{left%60:02d}" if end else "—:—",
        fraction=frac, next_caption=("FALLBACK · IF NEEDED" if target else "NEXT RECEIVER · PLANNED") if nxt else "SESSION",
        can_control=global_rx and bool(status.get("control_session")),
        can_skip=state in ("kiwi_requested","kiwi_connecting") and bool(status.get("visit") and status.get("receiver_id")),
        footer_color="#e7b85f" if nxt or switching else "#9aaec0")

def main():
    import tkinter as tk
    import tkinter.font as tf
    root=tk.Tk()
    root.title("Receiver VFO")
    width,height=650,176
    root.geometry(f"{width}x{height}+{max(0,root.winfo_screenwidth()-width-12)}+6")
    root.overrideredirect(True)
    root.attributes("-topmost",True)
    bg="#101820"; panel="#17232e"; line="#2a3b48"; fg="#e8f0f7"; muted="#a3b4c2"
    root.configure(background=bg)
    c=tk.Canvas(root,width=width,height=height,bg=bg,highlightthickness=0)
    c.pack(fill="both",expand=True)
    fonts={
        "tiny":tf.Font(family="DejaVu Sans",size=8,weight="bold"),
        "label":tf.Font(family="DejaVu Sans",size=10,weight="bold"),
        "small":tf.Font(family="DejaVu Sans",size=10),
        "freq":tf.Font(family="DejaVu Sans Mono",size=30,weight="bold"),
        "clock":tf.Font(family="DejaVu Sans Mono",size=18,weight="bold"),
    }
    def fit(text, font, max_width):
        if font.measure(text)<=max_width:return text
        while text and font.measure(text+"…")>max_width:text=text[:-1]
        return text+"…"
    def txt(x,y,text,font="small",color=fg,anchor="nw",max_width=None):
        f=fonts[font]
        if max_width:text=fit(text,f,max_width)
        c.create_text(x,y,text=text,font=f,fill=color,anchor=anchor)
    current={}
    pending_visit=None
    def do_skip():
        nonlocal pending_visit
        visit=current.get("visit"); receiver=current.get("receiver_id")
        if not visit or not receiver or pending_visit==visit:return
        dialog=tk.Toplevel(root)
        dialog.title("Skip receiver")
        dialog.configure(bg=bg)
        dialog.attributes("-topmost",True)
        dialog.transient(root)
        tk.Label(dialog,text="Skip this receiver?",bg=bg,fg=fg,font=fonts["label"]).pack(padx=22,pady=(16,6))
        tk.Label(dialog,text=current.get("receiver","Receiver"),bg=bg,fg=muted,wraplength=350,justify="left").pack(padx=22,pady=(0,8))
        tk.Label(dialog,text="Skip once, or exclude this SDR from future rotations?",bg=bg,fg=fg,wraplength=350).pack(padx=22,pady=(0,12))
        def choose(exclude):
            nonlocal pending_visit
            try:
                request_skip(visit,receiver,exclude)
                pending_visit=visit
            except OSError:
                from tkinter import messagebox
                messagebox.showerror("Skip failed","Unable to send request to receiver director.",parent=dialog)
            dialog.destroy()
        buttons=tk.Frame(dialog,bg=bg);buttons.pack(padx=14,pady=(0,16))
        for label,command in [("Skip once",lambda:choose(False)),("Skip & exclude",lambda:choose(True)),("Cancel",dialog.destroy)]:
            tk.Button(buttons,text=label,command=command,bg=panel,fg=fg,activebackground=line,activeforeground=fg,relief="flat",padx=9,pady=6).pack(side="left",padx=4)
        dialog.geometry(f"+{max(0,root.winfo_x()+130)}+{root.winfo_y()+45}")
        dialog.grab_set()
        dialog.focus_set()
    def override(action,value="",session=None):
        try:request_override(session or current.get("control_session"),action,value)
        except (OSError,ValueError) as exc:
            from tkinter import messagebox
            messagebox.showerror("Director control",str(exc),parent=root)
    def pick_receiver():
        choices=list(current.get("control_choices",[]))
        if current.get("receiver_id") and not any(x["id"]==current["receiver_id"] for x in choices):
            choices.insert(0,dict(id=current["receiver_id"],name=current.get("receiver","Current"),country=current.get("country",""),grid=current.get("grid","")))
        session=current.get("control_session")
        dialog=tk.Toplevel(root);dialog.title("Select receiver");dialog.attributes("-topmost",True)
        dialog.configure(bg=bg);dialog.transient(root)
        query=tk.StringVar()
        tk.Label(dialog,text="Choose an eligible receiver",bg=bg,fg=fg).pack(padx=12,pady=8)
        entry=tk.Entry(dialog,textvariable=query,width=60);entry.pack(padx=12,pady=4)
        listing=tk.Listbox(dialog,width=72,height=12,bg=panel,fg=fg,selectbackground="#345b62")
        listing.pack(padx=12,pady=6,fill="both",expand=True)
        shown=[]
        def update(*_):
            shown.clear();listing.delete(0,"end")
            for r in choices:
                label=f"{r['country']} · {r['grid']} · {r['name']}"
                if query.get().casefold() in label.casefold():
                    shown.append(r);listing.insert("end",label)
            if shown:listing.selection_set(0)
        def select(*_):
            if listing.curselection():
                try:request_override(session,"receiver",shown[listing.curselection()[0]]["id"])
                except (OSError,ValueError):pass
                dialog.destroy()
        query.trace_add("write",update);update()
        listing.bind("<Double-Button-1>",select)
        tk.Button(dialog,text="Take control",command=select).pack(pady=8)
        tk.Button(dialog,text="Cancel",command=dialog.destroy).pack(pady=4)
        dialog.bind("<Escape>",lambda e:dialog.destroy())
        dialog.grab_set();entry.focus_set()
    def pick_grid():
        from tkinter import simpledialog
        session=current.get("control_session")
        value=simpledialog.askstring("Target grid","Maidenhead locator (e.g. CN85 or JN36):",parent=root)
        if value:
            try:
                from kiwi_director import grid_center
                grid_center(value)
                request_override(session,"grid",value)
            except (ValueError,OSError) as exc:
                from tkinter import messagebox
                messagebox.showerror("Invalid target",str(exc),parent=root)
    popup=None
    def close_menu(*_):
        nonlocal popup
        if popup is not None:
            try:popup.grab_release();popup.destroy()
            except tk.TclError:pass
            popup=None
    def pick_frequency():
        from tkinter import simpledialog
        session=current.get("control_session")
        value=simpledialog.askstring("Manual frequency","Receive frequency in kHz (e.g. 7110 or 14070.5):",initialvalue=str(current.get("frequency_khz",7110)),parent=root)
        if value is not None:
            try:
                from session_profile import frequency
                request_override(session,"frequency",str(frequency(value)))
            except (ValueError,OSError) as exc:
                from tkinter import messagebox
                messagebox.showerror("Invalid frequency",str(exc),parent=root)
    def menu(event):
        nonlocal popup
        if popup is not None:
            close_menu();return "break"
        popup=tk.Toplevel(root);popup.title("Stream controls");popup.configure(bg=panel)
        popup.overrideredirect(True);popup.attributes("-topmost",True)
        win=popup
        def item(label,fn,enabled=True):
            def invoke():
                close_menu()
                fn()
            tk.Button(win,text=label,command=invoke,state="normal" if enabled else "disabled",anchor="w",
                      bg=panel,fg=fg,activebackground="#345b62",activeforeground=fg,disabledforeground=muted,
                      relief="flat",padx=12,pady=6).pack(fill="x")
        def rule():tk.Frame(win,bg=line,height=1).pack(fill="x",padx=8,pady=3)
        def choose_country():
            from tkinter import simpledialog
            names=sorted({r["country"] for r in current.get("control_choices",[]) if r.get("country")} | ({current["country"]} if current.get("country") else set()))
            if not names:return
            dialog=tk.Toplevel(root);dialog.title("Target country");dialog.attributes("-topmost",True);dialog.transient(root)
            listing=tk.Listbox(dialog,width=38,height=min(15,len(names)))
            listing.pack(padx=12,pady=8)
            for name in names:listing.insert("end",name)
            session=current.get("control_session")
            def choose(*_):
                if listing.curselection():
                    override("country",names[listing.curselection()[0]],session)
                    dialog.destroy()
            tk.Button(dialog,text="Select",command=choose).pack(pady=4)
            tk.Button(dialog,text="Cancel",command=dialog.destroy).pack(pady=4)
            listing.bind("<Double-Button-1>",choose);dialog.bind("<Escape>",lambda e:dialog.destroy())
            dialog.grab_set();listing.focus_set()
        item("Skip receiver…",do_skip,bool(current.get("visit") and current.get("receiver_id")))
        session=current.get("control_session")
        if session:
            rule()
            item("Choose receiver…",pick_receiver)
            item("Target grid…",pick_grid)
            item("Target country…",choose_country)
            item("Change frequency…",pick_frequency)
            item("Restore automatic frequency",lambda:override("auto-frequency",session=session),current.get("manual_frequency_khz") is not None)
            item("Return to auto",lambda:override("auto",session=session),bool(current.get("manual_override") or current.get("manual_frequency_khz") is not None))
        rule()
        for source,label in ((RX_SOURCE,"receiver audio"),(MIC_SOURCE,"microphone")):
            state=source_muted(source)
            def toggle(s=source,v=state):
                try:mute(s,not v)
                except Exception as exc:
                    from tkinter import messagebox
                    messagebox.showerror("Audio control",str(exc),parent=root)
            item(f"{'Unmute' if state else 'Mute'} {label}" if state is not None else f"{label.capitalize()} unavailable",toggle,state is not None)
        rule()
        item("Close menu  (Esc)",lambda:None)
        win.update_idletasks()
        x=min(event.x_root,root.winfo_screenwidth()-win.winfo_reqwidth()-4)
        y=min(event.y_root,root.winfo_screenheight()-win.winfo_reqheight()-4)
        win.geometry(f"+{max(0,x)}+{max(0,y)}")
        def outside(e):
            if not (win.winfo_rootx()<=e.x_root<win.winfo_rootx()+win.winfo_width() and win.winfo_rooty()<=e.y_root<win.winfo_rooty()+win.winfo_height()):
                close_menu();return "break"
        win.bind("<Escape>",close_menu)
        win.bind("<ButtonPress-1>",outside,add="+")
        win.bind("<ButtonPress-3>",outside,add="+")
        win.protocol("WM_DELETE_WINDOW",close_menu)
        win.grab_set();win.focus_force()
        return "break"
    audio_state={RX_SOURCE:None,MIC_SOURCE:None}
    def refresh_audio():
        for source in audio_state:audio_state[source]=source_muted(source)
        root.after(2000,refresh_audio)
    def paint(m):
        c.delete("all")
        c.create_rectangle(0,0,width-1,height-1,outline=line,width=1)
        c.create_rectangle(0,0,4,height,fill=m["accent"],outline="")
        c.create_oval(15,13,23,21,fill=m["accent"],outline="")
        txt(30,9,m["header"],"tiny",m["accent"])
        txt(178,9,m["region"],"tiny",muted,max_width=250)
        txt(width-14,9,m["phase"],"tiny",m["accent"],anchor="ne")
        c.create_line(15,29,width-15,29,fill=line)
        txt(16,34,m["frequency"],"freq")
        txt(18,83,"  ·  ".join(x for x in (m["mode"],m["bw"]) if x),"label",muted)
        c.create_line(326,40,326,105,fill=line)
        if m["broadcast"]:txt(18,101,m["broadcast"],"tiny",m["footer_color"],max_width=300)
        if current.get("manual_frequency_khz") is not None:txt(250,83,"MANUAL FREQ","tiny","#e7b85f")
        txt(342,38,m["location"],"label",fg,max_width=width-356)
        txt(342,63,m["receiver"],"small",muted,max_width=width-356)
        # Long receiver names are clipped with an ellipsis.
        c.create_rectangle(14,120,width-14,height-12,fill=panel,outline="")
        txt(25,123,m["next_caption"],"tiny",muted)
        txt(25,140,m["next"],"label",fg,max_width=440)
        txt(width-25,125,m["countdown"],"clock",m["footer_color"],anchor="ne")
        flags=[]
        if audio_state[RX_SOURCE] is True:flags.append("RX MUTED")
        if audio_state[MIC_SOURCE] is False:flags.append("MIC OPEN")
        if flags:txt(342,87," · ".join(flags),"tiny","#e7b85f",max_width=202)
        if current.get("control_error"):txt(342,104,current["control_error"],"tiny","#e7b85f",max_width=295)
        if m["can_skip"] or m["can_control"] or any(v is not None for v in audio_state.values()):
            c.create_rectangle(551,82,635,104,fill=panel,outline=line,tags="skip")
            c.create_text(593,93,text="Control  ▾",font=fonts["tiny"],fill=m["accent"],tags="skip")
            c.tag_bind("skip","<Button-1>",menu)
        c.create_rectangle(15,height-7,width-15,height-3,fill=line,outline="")
        if m["fraction"]>0:
            c.create_rectangle(15,height-7,15+(width-30)*m["fraction"],height-3,fill=m["accent"],outline="")
    def begin_drag(event):
        if "skip" in c.gettags("current"):
            root._drag=None
            return
        root._drag=(event.x_root-root.winfo_x(),event.y_root-root.winfo_y())
    def drag(event):
        if not getattr(root,"_drag",None):return
        x,y=root._drag
        root.geometry(f"+{event.x_root-x}+{event.y_root-y}")
    c.bind("<Button-3>",menu)
    c.bind("<ButtonPress-1>",begin_drag)
    c.bind("<B1-Motion>",drag)
    def refresh():
        try:
            status=json.loads(Path(os.environ.get("TUNING_STATUS_FILE",DEFAULT_STATUS_PATH)).read_text())
            current.clear();current.update(status)
            paint(display_model(status))
        except (OSError,ValueError,KeyError,TypeError):
            current.clear();paint(display_model({}))
        root.after(500,refresh)
    refresh()
    root.after(0,refresh_audio)
    root.mainloop()

if __name__=="__main__":
    main()
