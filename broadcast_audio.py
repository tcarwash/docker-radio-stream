"""Audio shaping for the encoder only, never the modem's RX input."""
import math

def filtered_command(command, gain_db=8):
    if not -20 <= gain_db <= 18 or not math.isfinite(gain_db):
        raise ValueError("stream gain must be -20 to 18 dB")
    if not command:
        return command
    cmd=list(command)
    i=cmd.index("pulse")
    cmd[i+1:i+1]=["-name","radio-stream-broadcast","-stream_name","Broadcast receiver audio"]
    i=cmd.index("-c:a")
    cmd[i:i]=["-af",f"volume={gain_db:g}dB,alimiter=limit=0.794:attack=5:release=80:level=false"]
    return cmd
