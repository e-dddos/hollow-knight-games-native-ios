#include <mach/mach.h>
#include <os/proc.h>

// iOS terminates the app when its footprint reaches a per-device limit
// (jetsam). Available is the headroom left below that limit.
extern "C" void NativeMemory_Read(unsigned long long* footprint, unsigned long long* available)
{
    task_vm_info_data_t info;
    mach_msg_type_number_t count = TASK_VM_INFO_COUNT;
    bool ok = task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&info, &count) == KERN_SUCCESS;
    *footprint = ok ? info.phys_footprint : 0;
    *available = os_proc_available_memory();
}
