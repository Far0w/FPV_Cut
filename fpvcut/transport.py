"""Find where an MPEG transport stream really ends.

Goggles reserve disk space ahead. A recording cut short by a crash or a flat
battery keeps an empty tail. FFmpeg then finds no duration, and searches every
empty byte for a packet each time it reads the file to the end.
"""
STRIDES = 188, 192, 204   # Some recorders add 4 or 16 bytes to each packet
RUN = 5                   # Consecutive packets that prove a stream
CHUNK = 1024 * 1024


def last_packet(data):
    """End of the last run of packets in this block, or None."""
    i = data.rfind(b'\x47')
    while i >= 0:
        for stride in STRIDES:
            if i >= (RUN-1)*stride and all(data[i-k*stride] == 0x47 for k in range(1, RUN)):
                return min(len(data), i+stride)
        i = data.rfind(b'\x47', 0, i)
    return None


def used_bytes(path):
    """Size of the recording without its empty tail."""
    size = end = path.stat().st_size
    with path.open('rb') as f:
        while end > 0:
            # Overlap the blocks, so a run across two of them still counts.
            start = max(0, end-CHUNK)
            f.seek(start)
            data = f.read(min(size, end+RUN*max(STRIDES))-start)
            if data.strip(b'\0'):
                found = last_packet(data)
                if found:
                    return start+found
            end = start
    return size


def source(path):
    """What FFmpeg should open: the file itself, or only its used part."""
    size = path.stat().st_size
    used = used_bytes(path)
    if size-used < CHUNK:
        return str(path)
    return f'subfile,,start,0,end,{used},,:{path}'
