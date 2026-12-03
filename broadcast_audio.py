"""Audio shaping for the encoder only, never the modem's RX input."""
import math

def filtered_command(command, gain_db=8, narration=False):
    if not -20 <= gain_db <= 18 or not math.isfinite(gain_db):
        raise ValueError("stream gain must be -20 to 18 dB")
    if not command:
        return command
    cmd=list(command)
    i=cmd.index("pulse")
    cmd[i+1:i+1]=["-name","radio-stream-broadcast","-stream_name","Broadcast receiver audio"]
    if narration:
        from narration import RX_SOURCE,MIC_SOURCE
        cmd[cmd.index("rx_audio.monitor")]=RX_SOURCE
        i=cmd.index("-map")
        cmd[i:i]=["-f","pulse","-name","radio-stream-narration","-i",MIC_SOURCE]
        cmd[cmd.index("1:a:0")]="[broadcast]"
        i=cmd.index("-c:a")
        cmd[i:i]=["-filter_complex",f"[1:a]volume={gain_db:g}dB[rx];[rx][2:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.794:attack=5:release=80:level=false[broadcast]"]
        return cmd
    i=cmd.index("-c:a")
    cmd[i:i]=["-af",f"volume={gain_db:g}dB,alimiter=limit=0.794:attack=5:release=80:level=false"]
    return cmd
