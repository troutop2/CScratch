"""Minimal SPIR-V shaders for the Vulkan scene pipeline."""
import struct


def string_words(s):
    b=s.encode("utf-8")+b"\0"
    b+=b"\0"*((-len(b))%4)
    return list(struct.unpack("<"+"I"*(len(b)//4),b))


def shader(fragment=False):
    words=[0x07230203,0x00010000,0,32,0]
    def op(code,*args): words.extend([((len(args)+1)<<16)|code,*args])
    op(17,1)                    # Shader
    op(14,0,1)                  # Logical, GLSL450
    if fragment:
        op(15,4,16,*string_words("main"),10,11)
        op(16,16,7)             # OriginUpperLeft
        op(71,10,30,0); op(71,11,30,0)
    else:
        op(15,0,16,*string_words("main"),10,11,12,13)
        op(71,10,30,0); op(71,11,30,1)
        op(71,12,11,0)          # Position
        op(71,13,30,0)
    op(19,1)                    # void
    op(33,2,1)                  # function type
    op(22,3,32)                 # float
    op(23,4,3,3); op(23,5,3,4)  # vec3, vec4
    op(32,6,1,4)                # Input vec3
    op(32,7,3,4); op(32,8,3,5)  # Output vec3, vec4
    op(43,3,9,0x3f800000)       # 1.0
    op(59,6,10,1)
    if fragment:
        op(59,8,11,3)
    else:
        op(59,6,11,1); op(59,8,12,3); op(59,7,13,3)
    op(54,1,16,0,2); op(248,17)
    op(61,4,18,10)
    op(81,3,19,18,0); op(81,3,20,18,1); op(81,3,21,18,2)
    op(80,5,22,19,20,21,9)
    if fragment: op(62,11,22)
    else:
        op(62,12,22)
        op(61,4,23,11); op(62,13,23)
    op(253); op(56)
    return struct.pack("<"+"I"*len(words),*words)
