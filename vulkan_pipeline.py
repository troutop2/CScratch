"""Vulkan triangle pipeline used for 3D scene preview."""
import ctypes as C
from vulkan_preview import U,I,F,P,H,structure,ptr,array_ptr,Extent2,Rect,Offset2,rectangle,PassBegin,clear_value
from spirv_shaders import shader


ShaderInfo=structure("ShaderInfo",[("s",U),("next",P),("flags",U),("size",C.c_size_t),("code",P)])
Stage=structure("Stage",[("s",U),("next",P),("flags",U),("stage",U),("module",H),("name",C.c_char_p),("spec",P)])
Binding=structure("Binding",[("binding",U),("stride",U),("rate",U)])
Attribute=structure("Attribute",[("location",U),("binding",U),("format",U),("offset",U)])
VertexInput=structure("VertexInput",[("s",U),("next",P),("flags",U),("bindingCount",U),("bindings",P),
    ("attributeCount",U),("attributes",P)])
Assembly=structure("Assembly",[("s",U),("next",P),("flags",U),("topology",U),("restart",U)])
Viewport=structure("Viewport",[("x",F),("y",F),("w",F),("h",F),("min",F),("max",F)])
ViewportState=structure("ViewportState",[("s",U),("next",P),("flags",U),("count",U),("viewports",P),
    ("scissorCount",U),("scissors",P)])
RasterState=structure("RasterState",[("s",U),("next",P),("flags",U),("depthClamp",U),("discard",U),
    ("polygon",U),("cull",U),("front",U),("depthBias",U),("constant",F),("clamp",F),("slope",F),("line",F)])
Multisample=structure("Multisample",[("s",U),("next",P),("flags",U),("samples",U),("shading",U),
    ("minShading",F),("mask",P),("alphaCoverage",U),("alphaOne",U)])
BlendAttachment=structure("BlendAttachment",[("enabled",U),("srcColor",U),("dstColor",U),("colorOp",U),
    ("srcAlpha",U),("dstAlpha",U),("alphaOp",U),("mask",U)])
Blend=structure("Blend",[("s",U),("next",P),("flags",U),("logic",U),("op",U),("count",U),("attachments",P),
    ("constants",F*4)])
Layout=structure("Layout",[("s",U),("next",P),("flags",U),("setCount",U),("sets",P),("pushCount",U),("pushes",P)])
Pipeline=structure("Pipeline",[("s",U),("next",P),("flags",U),("stageCount",U),("stages",P),("vertex",P),
    ("assembly",P),("tess",P),("viewport",P),("raster",P),("multisample",P),("depth",P),("blend",P),
    ("dynamic",P),("layout",H),("renderPass",H),("subpass",U),("base",H),("baseIndex",I)])


def bind(lib):
    sigs={"vkCreateShaderModule":(I,H,P,P,P),"vkDestroyShaderModule":(None,H,H,P),
          "vkCreatePipelineLayout":(I,H,P,P,P),"vkDestroyPipelineLayout":(None,H,H,P),
          "vkCreateGraphicsPipelines":(I,H,H,U,P,P,P),"vkDestroyPipeline":(None,H,H,P),
          "vkCmdBindPipeline":(None,H,U,H),"vkCmdBindVertexBuffers":(None,H,U,U,P,P),
          "vkCmdDraw":(None,H,U,U,U,U)}
    for name,(ret,*args) in sigs.items():
        f=getattr(lib,name); f.restype=ret; f.argtypes=args


def create(renderer,width,height):
    lib=renderer.lib; bind(lib)
    modules=[]
    for frag in (False,True):
        raw=shader(frag); code=(U*(len(raw)//4)).from_buffer_copy(raw)
        info=ShaderInfo(16,None,0,len(raw),array_ptr(code))
        modules.append(renderer._create("vkCreateShaderModule",info,"vkDestroyShaderModule"))
    stages=(Stage*2)(Stage(18,None,0,1,modules[0],b"main",None),
                     Stage(18,None,0,16,modules[1],b"main",None))
    binding=Binding(0,24,0)
    attrs=(Attribute*2)(Attribute(0,0,106,0),Attribute(1,0,106,12))
    vertex=VertexInput(19,None,0,1,ptr(binding),2,array_ptr(attrs))
    assembly=Assembly(20,None,0,3,0)
    vp=Viewport(0,0,width,height,0,1); scissor=rectangle(0,0,width,height)
    viewport=ViewportState(22,None,0,1,ptr(vp),1,ptr(scissor))
    raster=RasterState(23,None,0,0,0,0,0,0,0,0,0,0,1)
    ms=Multisample(24,None,0,1,0,0,None,0,0)
    attachment=BlendAttachment(0,1,0,0,1,0,0,15)
    blend=Blend(26,None,0,0,3,1,ptr(attachment),(F*4)(0,0,0,0))
    layout=renderer._create("vkCreatePipelineLayout",Layout(30,None,0,0,None,0,None),"vkDestroyPipelineLayout")
    info=Pipeline(28,None,0,2,array_ptr(stages),ptr(vertex),ptr(assembly),None,ptr(viewport),
                  ptr(raster),ptr(ms),None,ptr(blend),None,layout,renderer.pass_,0,None,-1)
    pipeline=H()
    renderer.check(lib.vkCreateGraphicsPipelines(renderer.device,None,1,ptr(info),None,C.byref(pipeline)))
    renderer.resources.append(("vkDestroyPipeline",pipeline))
    return pipeline
