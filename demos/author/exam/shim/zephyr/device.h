/* The shim of the first exam, with what more these drivers ask of the devicetree:

       ONE_OF_ITS_NAMES 1      the driver defines a device for each name it knows, and
                               only the one with HAS_vendor_part 1 is there
       E_name number           the position of a property in its list, where the driver
                               asks for both the position and the value (ENUMS 1)
       CHILDREN a b            the nodes below the device, with properties a_name ... */
#include_next <zephyr/device.h>
#ifndef EXAM_DEVICE_H
#define EXAM_DEVICE_H

#ifdef ONE_OF_ITS_NAMES
#undef DT_INST_FOREACH_STATUS_OKAY
#define DT_INST_FOREACH_STATUS_OKAY(fn)  COND_CODE_1(UTIL_CAT(HAS_, DT_DRV_COMPAT), (fn(0)), ())
#endif

#ifdef ENUMS
#undef DT_INST_ENUM_IDX
#define DT_INST_ENUM_IDX(inst, prop)     E_##prop
#endif
#define DT_INST_ENUM_IDX_OR(inst, prop, other)  COND_CODE_1(H_##prop, (P_##prop), (other))

#ifdef CHILDREN
#undef DT_PROP
#define DT_PROP(node, prop)              node##_##prop
#define DT_PROP_LEN(node, prop)          node##_##prop##_len
#define DT_INST_FOREACH_CHILD(inst, fn)  FOR_EACH(fn, (), CHILDREN)
#endif

/* No device here points to another one */
#define DT_INST_PHANDLE(inst, prop)      none
#define DT_NODE_HAS_STATUS(node, status) 0

#define DT_INST_PARENT(inst)             parent         /* a device that the case defines */
extern const struct device parent;

#endif
