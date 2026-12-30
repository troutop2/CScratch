"""Offscreen Vulkan framebuffer for the CScratch editor.

The scene frontend supplies opaque rectangles or scanline spans. Vulkan writes
them to a render target and copies the result to host memory for the Tk view.
No Vulkan SDK is needed for this preview path, only a 64-bit Vulkan loader.
"""
import ctypes as C
import ctypes.util
import os

U, I, F, P = C.c_uint32, C.c_int32, C.c_float, C.c_void_p
H = P
MAX = 0xffffffff


def structure(name, fields):
    return type(name, (C.Structure,), {"_fields_": fields})


def ptr(value):
    return C.cast(C.pointer(value), P)


def array_ptr(value):
    return C.cast(value, P)


App = structure("App", [("s", U), ("next", P), ("name", C.c_char_p), ("version", U),
                         ("engine", C.c_char_p), ("engineVersion", U), ("api", U)])
InstanceInfo = structure("InstanceInfo", [("s", U), ("next", P), ("flags", U), ("app", P),
    ("layerCount", U), ("layers", P), ("extensionCount", U), ("extensions", P)])
QueueProps = structure("QueueProps", [("flags", U), ("count", U), ("timestamp", U),
    ("granularity", U * 3)])
QueueInfo = structure("QueueInfo", [("s", U), ("next", P), ("flags", U), ("family", U),
    ("count", U), ("priorities", P)])
DeviceInfo = structure("DeviceInfo", [("s", U), ("next", P), ("flags", U), ("queueCount", U),
    ("queues", P), ("layerCount", U), ("layers", P), ("extensionCount", U), ("extensions", P), ("features", P)])
MemoryType = structure("MemoryType", [("flags", U), ("heap", U)])
MemoryHeap = structure("MemoryHeap", [("size", C.c_uint64), ("flags", U)])
MemoryProps = structure("MemoryProps", [("typeCount", U), ("types", MemoryType * 32),
    ("heapCount", U), ("heaps", MemoryHeap * 16)])
Extent = structure("Extent", [("width", U), ("height", U), ("depth", U)])
Offset = structure("Offset", [("x", I), ("y", I), ("z", I)])
Offset2 = structure("Offset2", [("x", I), ("y", I)])
Extent2 = structure("Extent2", [("width", U), ("height", U)])
Rect = structure("Rect", [("offset", Offset2), ("extent", Extent2)])
ImageInfo = structure("ImageInfo", [("s", U), ("next", P), ("flags", U), ("type", U), ("format", U),
    ("extent", Extent), ("mips", U), ("layers", U), ("samples", U), ("tiling", U), ("usage", U),
    ("sharing", U), ("familyCount", U), ("families", P), ("layout", U)])
Requirements = structure("Requirements", [("size", C.c_uint64), ("alignment", C.c_uint64), ("bits", U)])
Allocation = structure("Allocation", [("s", U), ("next", P), ("size", C.c_uint64), ("index", U)])
Components = structure("Components", [("r", U), ("g", U), ("b", U), ("a", U)])
Subrange = structure("Subrange", [("aspect", U), ("mip", U), ("levels", U), ("layer", U), ("layers", U)])
ViewInfo = structure("ViewInfo", [("s", U), ("next", P), ("flags", U), ("image", H), ("type", U),
    ("format", U), ("components", Components), ("range", Subrange)])
Attachment = structure("Attachment", [("flags", U), ("format", U), ("samples", U), ("load", U),
    ("store", U), ("stencilLoad", U), ("stencilStore", U), ("initial", U), ("final", U)])
Reference = structure("Reference", [("attachment", U), ("layout", U)])
Subpass = structure("Subpass", [("flags", U), ("bind", U), ("inputCount", U), ("inputs", P),
    ("colorCount", U), ("colors", P), ("resolves", P), ("depth", P), ("preserveCount", U), ("preserves", P)])
Dependency = structure("Dependency", [("src", U), ("dst", U), ("srcStage", U), ("dstStage", U),
    ("srcAccess", U), ("dstAccess", U), ("flags", U)])
PassInfo = structure("PassInfo", [("s", U), ("next", P), ("flags", U), ("attachmentCount", U),
    ("attachments", P), ("subpassCount", U), ("subpasses", P), ("dependencyCount", U), ("dependencies", P)])
FramebufferInfo = structure("FramebufferInfo", [("s", U), ("next", P), ("flags", U), ("renderPass", H),
    ("count", U), ("attachments", P), ("width", U), ("height", U), ("layers", U)])
BufferInfo = structure("BufferInfo", [("s", U), ("next", P), ("flags", U), ("size", C.c_uint64),
    ("usage", U), ("sharing", U), ("familyCount", U), ("families", P)])
PoolInfo = structure("PoolInfo", [("s", U), ("next", P), ("flags", U), ("family", U)])
CommandAlloc = structure("CommandAlloc", [("s", U), ("next", P), ("pool", H), ("level", U), ("count", U)])
CommandBegin = structure("CommandBegin", [("s", U), ("next", P), ("flags", U), ("inheritance", P)])


class Clear(C.Union):
    _fields_ = [("color", F * 4), ("words", U * 4)]


PassBegin = structure("PassBegin", [("s", U), ("next", P), ("pass_", H), ("framebuffer", H),
    ("area", Rect), ("count", U), ("clears", P)])
ClearAttachment = structure("ClearAttachment", [("aspect", U), ("index", U), ("value", Clear)])
ClearRect = structure("ClearRect", [("rect", Rect), ("layer", U), ("layers", U)])
Layers = structure("Layers", [("aspect", U), ("mip", U), ("layer", U), ("layers", U)])
Copy = structure("Copy", [("offset", C.c_uint64), ("row", U), ("height", U), ("sub", Layers),
    ("imageOffset", Offset), ("extent", Extent)])
Submit = structure("Submit", [("s", U), ("next", P), ("waitCount", U), ("waits", P), ("stages", P),
    ("commandCount", U), ("commands", P), ("signalCount", U), ("signals", P)])
BufferBarrier = structure("BufferBarrier", [("s", U), ("next", P), ("srcAccess", U), ("dstAccess", U),
    ("srcFamily", U), ("dstFamily", U), ("buffer", H), ("offset", C.c_uint64), ("size", C.c_uint64)])


def rectangle(x, y, w, h):
    return Rect(Offset2(x, y), Extent2(w, h))


def clear_value(color):
    value = Clear()
    value.color[:] = [max(0, min(255, int(v))) / 255 for v in (*color[:3], 255)]
    return value


class VulkanPreview:
    def __init__(self):
        if C.sizeof(P) != 8:
            raise RuntimeError("Vulkan preview requires 64-bit Python.")
        name = "vulkan-1.dll" if os.name == "nt" else (ctypes.util.find_library("vulkan") or "libvulkan.so.1")
        try:
            self.lib = (C.WinDLL if os.name == "nt" else C.CDLL)(name)
        except OSError as e:
            raise RuntimeError("Vulkan loader not found. Install a Vulkan graphics driver.") from e
        self.instance, self.device, self.queue = H(), H(), H()
        self.resources = []
        self.size = None
        self._bind()
        try:
            self._init_device()
        except Exception:
            self.close()
            raise

    def _bind(self):
        signatures = {
            "vkCreateInstance": (I, P, P, P), "vkDestroyInstance": (None, H, P),
            "vkEnumeratePhysicalDevices": (I, H, P, P),
            "vkGetPhysicalDeviceQueueFamilyProperties": (None, H, P, P),
            "vkGetPhysicalDeviceMemoryProperties": (None, H, P),
            "vkCreateDevice": (I, H, P, P, P), "vkDestroyDevice": (None, H, P),
            "vkGetDeviceQueue": (None, H, U, U, P), "vkDeviceWaitIdle": (I, H),
            "vkCreateImage": (I, H, P, P, P), "vkDestroyImage": (None, H, H, P),
            "vkGetImageMemoryRequirements": (None, H, H, P),
            "vkAllocateMemory": (I, H, P, P, P), "vkFreeMemory": (None, H, H, P),
            "vkBindImageMemory": (I, H, H, H, C.c_uint64),
            "vkCreateImageView": (I, H, P, P, P), "vkDestroyImageView": (None, H, H, P),
            "vkCreateRenderPass": (I, H, P, P, P), "vkDestroyRenderPass": (None, H, H, P),
            "vkCreateFramebuffer": (I, H, P, P, P), "vkDestroyFramebuffer": (None, H, H, P),
            "vkCreateBuffer": (I, H, P, P, P), "vkDestroyBuffer": (None, H, H, P),
            "vkGetBufferMemoryRequirements": (None, H, H, P),
            "vkBindBufferMemory": (I, H, H, H, C.c_uint64),
            "vkMapMemory": (I, H, H, C.c_uint64, C.c_uint64, U, P), "vkUnmapMemory": (None, H, H),
            "vkCreateCommandPool": (I, H, P, P, P), "vkDestroyCommandPool": (None, H, H, P),
            "vkAllocateCommandBuffers": (I, H, P, P), "vkResetCommandPool": (I, H, H, U),
            "vkBeginCommandBuffer": (I, H, P), "vkEndCommandBuffer": (I, H),
            "vkCmdBeginRenderPass": (None, H, P, U), "vkCmdEndRenderPass": (None, H),
            "vkCmdClearAttachments": (None, H, U, P, U, P),
            "vkCmdCopyImageToBuffer": (None, H, H, U, H, U, P),
            "vkCmdPipelineBarrier": (None, H, U, U, U, U, P, U, P, U, P),
            "vkQueueSubmit": (I, H, U, P, H), "vkQueueWaitIdle": (I, H),
        }
        for name, (restype, *args) in signatures.items():
            f = getattr(self.lib, name)
            f.restype, f.argtypes = restype, args

    @staticmethod
    def check(result):
        if result != 0: raise RuntimeError("Vulkan returned VkResult " + str(result))

    def _init_device(self):
        app = App(0, None, b"CScratch", 1, b"CScratch preview", 1, 1 << 22)
        info = InstanceInfo(1, None, 0, ptr(app), 0, None, 0, None)
        self.check(self.lib.vkCreateInstance(ptr(info), None, C.byref(self.instance)))
        count = U()
        self.check(self.lib.vkEnumeratePhysicalDevices(self.instance, C.byref(count), None))
        devices = (H * count.value)()
        self.check(self.lib.vkEnumeratePhysicalDevices(self.instance, C.byref(count), devices))
        for device in devices:
            n = U()
            self.lib.vkGetPhysicalDeviceQueueFamilyProperties(device, C.byref(n), None)
            props = (QueueProps * n.value)()
            self.lib.vkGetPhysicalDeviceQueueFamilyProperties(device, C.byref(n), props)
            family = next((i for i, p in enumerate(props) if p.count and p.flags & 1), None)
            if family is None: continue
            self.physical, self.family = device, family
            break
        else: raise RuntimeError("No Vulkan graphics queue available.")
        priority = F(1)
        queue = QueueInfo(2, None, 0, self.family, 1, ptr(priority))
        info = DeviceInfo(3, None, 0, 1, ptr(queue), 0, None, 0, None, None)
        self.check(self.lib.vkCreateDevice(self.physical, ptr(info), None, C.byref(self.device)))
        self.queue = H()
        self.lib.vkGetDeviceQueue(self.device, self.family, 0, C.byref(self.queue))
        self.memory = MemoryProps()
        self.lib.vkGetPhysicalDeviceMemoryProperties(self.physical, C.byref(self.memory))

    def _create(self, function, info, destroy):
        handle = H()
        self.check(getattr(self.lib, function)(self.device, ptr(info), None, C.byref(handle)))
        self.resources.append((destroy, handle))
        return handle

    def _allocate(self, req, flags):
        index = next((i for i in range(self.memory.typeCount)
                      if req.bits & (1 << i) and self.memory.types[i].flags & flags == flags), None)
        if index is None: raise RuntimeError("No compatible Vulkan memory type.")
        info = Allocation(5, None, req.size, index)
        return self._create("vkAllocateMemory", info, "vkFreeMemory")

    def _clear_resources(self):
        if self.device:
            self.lib.vkDeviceWaitIdle(self.device)
            # Objects must be destroyed before their bound memory is freed.
            for fn, handle in reversed(self.resources):
                if fn != "vkFreeMemory": getattr(self.lib, fn)(self.device, handle, None)
            for fn, handle in reversed(self.resources):
                if fn == "vkFreeMemory": self.lib.vkFreeMemory(self.device, handle, None)
        self.resources.clear()
        self.size = None
        self.pipeline = None
        self.vertex_buffer = None

    def resize(self, width, height):
        if self.size == (width, height): return
        if not 1 <= width <= 4096 or not 1 <= height <= 4096:
            raise ValueError("Preview dimensions must be between 1 and 4096.")
        self._clear_resources()
        try:
            image_info = ImageInfo(14, None, 0, 1, 37, Extent(width, height, 1), 1, 1, 1, 0, 0x11, 0, 0, None, 0)
            self.image = self._create("vkCreateImage", image_info, "vkDestroyImage")
            req = Requirements()
            self.lib.vkGetImageMemoryRequirements(self.device, self.image, C.byref(req))
            memory = self._allocate(req, 1)
            self.check(self.lib.vkBindImageMemory(self.device, self.image, memory, 0))
            view = ViewInfo(15, None, 0, self.image, 1, 37, Components(0, 0, 0, 0), Subrange(1, 0, 1, 0, 1))
            self.view = self._create("vkCreateImageView", view, "vkDestroyImageView")
            attachment = Attachment(0, 37, 1, 1, 0, 2, 1, 0, 6)
            ref = Reference(0, 2)
            sub = Subpass(0, 0, 0, None, 1, ptr(ref), None, None, 0, None)
            deps = (Dependency * 2)(Dependency(MAX, 0, 1, 0x400, 0, 0x100, 0),
                                     Dependency(0, MAX, 0x400, 0x1000, 0x100, 0x800, 0))
            rp = PassInfo(38, None, 0, 1, ptr(attachment), 1, ptr(sub), 2, array_ptr(deps))
            self.pass_ = self._create("vkCreateRenderPass", rp, "vkDestroyRenderPass")
            view_handle = H(self.view.value)
            fb = FramebufferInfo(37, None, 0, self.pass_, 1, ptr(view_handle), width, height, 1)
            self.fb = self._create("vkCreateFramebuffer", fb, "vkDestroyFramebuffer")
            self.byte_count = width * height * 4
            buf = BufferInfo(12, None, 0, self.byte_count, 2, 0, 0, None)
            self.buffer = self._create("vkCreateBuffer", buf, "vkDestroyBuffer")
            self.lib.vkGetBufferMemoryRequirements(self.device, self.buffer, C.byref(req))
            self.read_memory = self._allocate(req, 2 | 4)
            self.check(self.lib.vkBindBufferMemory(self.device, self.buffer, self.read_memory, 0))
            pool = PoolInfo(39, None, 0, self.family)
            self.pool = self._create("vkCreateCommandPool", pool, "vkDestroyCommandPool")
            alloc = CommandAlloc(40, None, self.pool, 0, 1)
            self.cmd = H()
            self.check(self.lib.vkAllocateCommandBuffers(self.device, ptr(alloc), C.byref(self.cmd)))
            self.size = width, height
        except Exception:
            self._clear_resources()
            raise

    def render(self, width, height, background, rectangles=()):
        self.resize(width, height)
        lib = self.lib
        self.check(lib.vkResetCommandPool(self.device, self.pool, 0))
        begin = CommandBegin(42, None, 1, None)
        self.check(lib.vkBeginCommandBuffer(self.cmd, ptr(begin)))
        color = clear_value(background)
        rp = PassBegin(43, None, self.pass_, self.fb, rectangle(0, 0, width, height), 1, ptr(color))
        lib.vkCmdBeginRenderPass(self.cmd, ptr(rp), 0)
        # Group adjacent spans with identical colors into one Vulkan command.
        current, batch = None, []
        def flush():
            if not batch: return
            attachment = ClearAttachment(1, 0, clear_value(current))
            rects = (ClearRect * len(batch))(*(ClearRect(rectangle(*r), 0, 1) for r in batch))
            lib.vkCmdClearAttachments(self.cmd, 1, ptr(attachment), len(batch), array_ptr(rects))
        for x, y, w, h, rgb in rectangles:
            x, y, w, h = int(x), int(y), int(w), int(h)
            x2, y2 = min(width, x+w), min(height, y+h)
            x, y = max(0, x), max(0, y)
            if x2 <= x or y2 <= y: continue
            rgb = tuple(rgb[:3])
            if rgb != current:
                flush()
                current, batch = rgb, []
            batch.append((x, y, x2-x, y2-y))
        flush()
        return self._finish(width, height)

    def render_triangles(self, width, height, background, triangles):
        """Draw colored screen-space triangles using a Vulkan graphics pipeline."""
        self.resize(width, height)
        from vulkan_pipeline import create
        if not self.pipeline:
            self.pipeline = create(self, width, height)
        vertices = []
        for points, rgb in triangles:
            for x, y in points:
                vertices.extend((2*x/width-1, 2*y/height-1, 0.0,
                                 rgb[0]/255, rgb[1]/255, rgb[2]/255))
        count = len(vertices)//6
        if count > 1000000: raise ValueError("Scene exceeds the preview vertex limit.")
        if count:
            data = (F*len(vertices))(*vertices)
            size = C.sizeof(data)
            if not self.vertex_buffer or size > self.vertex_capacity:
                # Rebuild on growth so all bound resources retain a simple lifetime.
                if self.vertex_buffer:
                    self._clear_resources()
                    self.resize(width, height)
                    from vulkan_pipeline import create
                    self.pipeline = create(self, width, height)
                self.vertex_capacity = max(4096, 1 << (size-1).bit_length())
                info = BufferInfo(12, None, 0, self.vertex_capacity, 0x80, 0, 0, None)
                self.vertex_buffer = self._create("vkCreateBuffer", info, "vkDestroyBuffer")
                req = Requirements()
                self.lib.vkGetBufferMemoryRequirements(self.device, self.vertex_buffer, C.byref(req))
                self.vertex_memory = self._allocate(req, 2 | 4)
                self.check(self.lib.vkBindBufferMemory(self.device, self.vertex_buffer, self.vertex_memory, 0))
            mapped = P()
            self.check(self.lib.vkMapMemory(self.device, self.vertex_memory, 0, size, 0, C.byref(mapped)))
            try: C.memmove(mapped, data, size)
            finally: self.lib.vkUnmapMemory(self.device, self.vertex_memory)
        lib = self.lib
        self.check(lib.vkResetCommandPool(self.device, self.pool, 0))
        begin = CommandBegin(42, None, 1, None)
        self.check(lib.vkBeginCommandBuffer(self.cmd, ptr(begin)))
        color = clear_value(background)
        rp = PassBegin(43, None, self.pass_, self.fb, rectangle(0, 0, width, height), 1, ptr(color))
        lib.vkCmdBeginRenderPass(self.cmd, ptr(rp), 0)
        if count:
            lib.vkCmdBindPipeline(self.cmd, 0, self.pipeline)
            buffer, offset = H(self.vertex_buffer.value), C.c_uint64(0)
            lib.vkCmdBindVertexBuffers(self.cmd, 0, 1, ptr(buffer), ptr(offset))
            lib.vkCmdDraw(self.cmd, count, 1, 0, 0)
        return self._finish(width, height)

    def _finish(self, width, height):
        lib = self.lib
        lib.vkCmdEndRenderPass(self.cmd)
        copy = Copy(0, 0, 0, Layers(1, 0, 0, 1), Offset(0, 0, 0), Extent(width, height, 1))
        lib.vkCmdCopyImageToBuffer(self.cmd, self.image, 6, self.buffer, 1, ptr(copy))
        barrier = BufferBarrier(44, None, 0x1000, 0x2000, MAX, MAX, self.buffer, 0, self.byte_count)
        lib.vkCmdPipelineBarrier(self.cmd, 0x1000, 0x4000, 0, 0, None, 1, ptr(barrier), 0, None)
        self.check(lib.vkEndCommandBuffer(self.cmd))
        cmd = H(self.cmd.value)
        submit = Submit(4, None, 0, None, None, 1, ptr(cmd), 0, None)
        self.check(lib.vkQueueSubmit(self.queue, 1, ptr(submit), None))
        self.check(lib.vkQueueWaitIdle(self.queue))
        mapped = P()
        self.check(lib.vkMapMemory(self.device, self.read_memory, 0, self.byte_count, 0, C.byref(mapped)))
        try: return C.string_at(mapped, self.byte_count)
        finally: lib.vkUnmapMemory(self.device, self.read_memory)

    def close(self):
        if getattr(self, "device", None):
            self._clear_resources()
            self.lib.vkDestroyDevice(self.device, None)
            self.device = H()
        if getattr(self, "instance", None):
            self.lib.vkDestroyInstance(self.instance, None)
            self.instance = H()
