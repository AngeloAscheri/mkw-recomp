// The C library's memset on the host, for every version. The SDK's stores 8 bytes at a time, and lifted each store also
// marks its page: 3 GB/s. In a 1.9.0 Grand Prix's profile it held one thread, with the others waiting, for most of a
// frame of 217 ms (loading) and one of 92 ms (racing) (paths1, Radeon 660M, 22/12/2026). The host's, against the lifted
// code (tools/cpu/lifted_fn.py): 16 bytes 19 ns for 37, 4 KiB 0.08 us for 1.27, 64 MiB 3.9 ms for 22.6, and the same
// bytes over every size to 699 at 17 alignments. memcpy is nvn_api_core.c's: a copy may read what the GPU wrote.
#include <string.h>

#include "host.h"

static void ov_memset(Cpu *c) {
    uint64_t dst = arg_x(c, 0), n = arg_x(c, 2);
    memset((void *)(uintptr_t)dst, (int)(uint8_t)arg_x(c, 1), n);
    mem_mark(dst, n);   // the lifted code's stores mark their pages; this runs on the host (memory_marks.c)
    ret_x(c, dst);
}
HOST_OVERRIDE("memset", ov_memset);
