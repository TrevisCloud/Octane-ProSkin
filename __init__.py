bl_info = {
    "name": "Octane Pro Skin",
    "author": "TrevisCloud",
    "version": (13, 0),
    "blender": (4, 5, 2),
    "location": "View3D > N-Panel > Octane Skin",
    "description": "Intelligent Auto-Detect from ANY texture slot",
    "category": "Material",
}

import bpy
import os

# ------------------------------------------------------------------------
#   LIVE UPDATE ENGINE
# ------------------------------------------------------------------------

def update_socket(mat, node_label, socket_name, value):
    if not mat or not mat.node_tree: return
    target_node = None
    for node in mat.node_tree.nodes:
        if node.label == node_label:
            target_node = node; break
    if target_node:
        if socket_name in target_node.inputs:
            target_node.inputs[socket_name].default_value = value
            return
        for inp in target_node.inputs:
            if socket_name.lower() in inp.name.lower():
                inp.default_value = value; return

def run_updates(self, context):
    obj = context.active_object
    if not obj or not obj.active_material: return
    mat = obj.active_material
    if mat.octane_skin != self: return 

    update_socket(mat, "SKIN_CORRECT", "Brightness", self.alb_bright)
    update_socket(mat, "SKIN_STD_SURF", "Subsurface scale", self.sss_scale)
    update_socket(mat, "SKIN_STD_SURF", "Subsurface", self.sss_weight)
    update_socket(mat, "SKIN_STD_SURF", "Specular anisotropy", self.spec_anisotropy)
    update_socket(mat, "SKIN_STD_SURF", "Coat roughness", self.coat_roughness)
    update_socket(mat, "SKIN_STD_SURF", "Coat", 1.0 if self.use_dual_lobe else 0.0)
    update_socket(mat, "SKIN_DIRT", "Strength", self.cavity_strength)

# ------------------------------------------------------------------------
#   PROPERTIES
# ------------------------------------------------------------------------

class OCTANE_SKIN_MaterialProps(bpy.types.PropertyGroup):
    # Textures
    tex_diffuse: bpy.props.StringProperty(name="Diffuse", subtype='FILE_PATH')
    tex_specular: bpy.props.StringProperty(name="Specular", subtype='FILE_PATH')
    tex_roughness: bpy.props.StringProperty(name="Roughness", subtype='FILE_PATH')
    tex_normal: bpy.props.StringProperty(name="Normal", subtype='FILE_PATH')
    tex_sss: bpy.props.StringProperty(name="SSS Map", subtype='FILE_PATH')
    tex_disp: bpy.props.StringProperty(name="Displacement", subtype='FILE_PATH')

    # Settings
    alb_bright: bpy.props.FloatProperty(name="Brightness", default=1.0, min=0.0, max=3.0, update=run_updates)
    alb_sat: bpy.props.FloatProperty(name="Saturation", default=1.0, min=0.0, max=3.0, update=run_updates)
    alb_gamma: bpy.props.FloatProperty(name="Gamma", default=1.0, min=0.1, max=3.0, update=run_updates)

    sss_weight: bpy.props.FloatProperty(name="SSS Weight", default=1.0, min=0.0, max=1.0, update=run_updates)
    sss_scale: bpy.props.FloatProperty(name="SSS Depth", default=1.0, min=0.0, max=100.0, update=run_updates)

    use_dual_lobe: bpy.props.BoolProperty(name="Dual Lobe (Coat)", default=True, update=run_updates)
    coat_roughness: bpy.props.FloatProperty(name="Coat Roughness", default=0.35, min=0.0, max=1.0, update=run_updates)
    spec_anisotropy: bpy.props.FloatProperty(name="Anisotropy", default=0.3, min=0.0, max=1.0, update=run_updates)
    cavity_strength: bpy.props.FloatProperty(name="Pore Detail", default=0.2, min=0.0, max=1.0, update=run_updates)

# ------------------------------------------------------------------------
#   SMART AUTO-DETECT (v13.0 - Robust)
# ------------------------------------------------------------------------

class OCTANE_OT_SmartDetect(bpy.types.Operator):
    bl_idname = "octane.smart_detect"
    bl_label = "Auto-Detect Maps"
    
    def execute(self, context):
        mat = context.active_object.active_material
        if not mat: return {'CANCELLED'}
        props = mat.octane_skin
        
        # 1. FIND SEED FILE (Check all slots)
        seed_path = None
        if props.tex_diffuse: seed_path = props.tex_diffuse
        elif props.tex_specular: seed_path = props.tex_specular
        elif props.tex_roughness: seed_path = props.tex_roughness
        elif props.tex_normal: seed_path = props.tex_normal
        elif props.tex_sss: seed_path = props.tex_sss
        
        if not seed_path:
            self.report({'WARNING'}, "Please load at least ONE texture map first.")
            return {'CANCELLED'}

        # Ensure absolute path
        abs_seed = bpy.path.abspath(seed_path)
        if not os.path.exists(abs_seed):
             self.report({'ERROR'}, "File not found on disk.")
             return {'CANCELLED'}
             
        folder = os.path.dirname(abs_seed)
        filename = os.path.basename(abs_seed)
        
        # 2. DETERMINE BASE NAME
        # We strip known suffixes to find the "Root" name
        # e.g. "Face_WSNormal.png" -> "Face"
        
        # Extensive list based on your screenshots + standards
        suffixes = [
            # Diffuse
            '_diffuse', '_diff', '_albedo', '_color', '_col', '_bcbmap', '_basecolor',
            # Specular
            '_specular', '_specmask', '_spec', '_reflection', '_refl', '_metallic', '_metal',
            # Roughness
            '_roughness', '_rough', '_glossiness', '_gloss', 
            # Normal
            '_normal', '_norm', '_nrm', '_wsnormal', '_nbmap', '_bump',
            # SSS
            '_sssmap', '_sss', '_translucency', '_transmap', '_trans', '_scatter',
            # Disp
            '_displacement', '_disp', '_height'
        ]
        
        name_lower = os.path.splitext(filename)[0].lower()
        base_name = ""
        
        # Check if name ends with suffix
        for s in suffixes:
            if name_lower.endswith(s):
                base_name = name_lower[:-len(s)]
                break
        
        # Handle "Diffuse.png" case (Base is empty, or generic)
        if base_name == "" and name_lower not in [s.strip('_') for s in suffixes]:
             base_name = name_lower # The whole name is the base?
        
        # Clean up
        base_name = base_name.strip(" _-")
        
        self.report({'INFO'}, f"Scanning for base: '{base_name}'")

        # 3. SCAN FOLDER
        count = 0
        files = os.listdir(folder)
        
        for f in files:
            if f == filename: continue # Skip self
            
            lower_f = f.lower()
            
            # Filter: Must start with base_name (unless base_name is empty, then generic match)
            if base_name and base_name not in lower_f:
                continue
                
            full_path = os.path.join(folder, f)
            
            # Logic: Check for keywords in the filename
            # DIFFUSE
            if not props.tex_diffuse and any(x in lower_f for x in ['diff', 'col', 'albedo', 'bcbmap']):
                props.tex_diffuse = full_path; count+=1
            
            # SPECULAR
            elif not props.tex_specular and any(x in lower_f for x in ['spec', 'refl', 'metal', 'shiny']):
                props.tex_specular = full_path; count+=1
                
            # ROUGHNESS
            elif not props.tex_roughness and any(x in lower_f for x in ['rough', 'gloss']):
                props.tex_roughness = full_path; count+=1
                
            # NORMAL
            elif not props.tex_normal and any(x in lower_f for x in ['norm', 'nrm', 'bump', 'nbmap']):
                props.tex_normal = full_path; count+=1
                
            # SSS
            elif not props.tex_sss and any(x in lower_f for x in ['sss', 'trans', 'scatter']):
                props.tex_sss = full_path; count+=1
                
            # DISPLACEMENT
            elif not props.tex_disp and any(x in lower_f for x in ['disp', 'height']):
                props.tex_disp = full_path; count+=1
                
        self.report({'INFO'}, f"Auto-Detect found {count} maps.")
        return {'FINISHED'}

# ------------------------------------------------------------------------
#   BUILDER (Standard Surface)
# ------------------------------------------------------------------------

def load_image_safe(nodes, path, location, label, uv_node):
    if not path: return None
    abs_path = bpy.path.abspath(path)
    if not os.path.exists(abs_path): return None
    
    img_node = nodes.new('OctaneRGBImage')
    img_node.label = label
    img_node.location = location
    try:
        img_node.image = bpy.data.images.load(abs_path, check_existing=True)
        img_node.inputs['Legacy gamma'].default_value = 2.2
    except: pass
    
    if uv_node:
        nodes.id_data.links.new(uv_node.outputs[0], img_node.inputs['Projection'])
    return img_node

class OCTANE_OT_BuildSkin(bpy.types.Operator):
    bl_idname = "octane.build_skin_v13"
    bl_label = "Build Standard Surface"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = context.active_object.active_material
        if not mat: return {'CANCELLED'}
        props = mat.octane_skin
        
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        # Master Node
        std = nodes.new('OctaneStandardSurfaceMaterial')
        std.label = "SKIN_STD_SURF"
        std.location = (300, 0)
        
        out = nodes.new('ShaderNodeOutputMaterial')
        out.location = (600, 0)
        links.new(std.outputs[0], out.inputs['Surface'])

        # Defaults
        std.inputs['Base color'].default_value = (0.8, 0.6, 0.5, 1.0)
        std.inputs['Specular roughness'].default_value = 0.4
        std.inputs['Specular IOR'].default_value = 1.45
        std.inputs['Specular anisotropy'].default_value = props.spec_anisotropy
        std.inputs['Subsurface'].default_value = props.sss_weight
        std.inputs['Subsurface scale'].default_value = props.sss_scale
        
        if props.use_dual_lobe:
            std.inputs['Coat'].default_value = 1.0
            std.inputs['Coat roughness'].default_value = props.coat_roughness
            std.inputs['Coat IOR'].default_value = 1.35

        # UV
        uv = nodes.new('OctaneMeshUVProjection')
        uv.location = (-1500, 300)

        # Diffuse
        img_alb = load_image_safe(nodes, props.tex_diffuse, (-1000, 300), "IMG_ALBEDO", uv)
        cc = nodes.new('OctaneColorCorrection')
        cc.label = "SKIN_CORRECT"
        cc.location = (-600, 300)
        cc.inputs['Brightness'].default_value = props.alb_bright
        
        if img_alb:
            links.new(img_alb.outputs[0], cc.inputs[0])
            links.new(cc.outputs[0], std.inputs['Base color'])

        # Specular
        img_spec = load_image_safe(nodes, props.tex_specular, (-1000, 0), "IMG_SPEC", uv)
        if img_spec: links.new(img_spec.outputs[0], std.inputs['Specular'])
        else: std.inputs['Specular'].default_value = 0.5

        # Roughness
        img_rough = load_image_safe(nodes, props.tex_roughness, (-1000, -300), "IMG_ROUGH", uv)
        if img_rough: links.new(img_rough.outputs[0], std.inputs['Specular roughness'])

        # SSS
        img_sss = load_image_safe(nodes, props.tex_sss, (-1000, -550), "IMG_SSS", uv)
        if img_sss: links.new(img_sss.outputs[0], std.inputs['Subsurface color'])
        else: std.inputs['Subsurface color'].default_value = (0.8, 0.4, 0.3, 1.0)

        # Normal
        img_norm = load_image_safe(nodes, props.tex_normal, (-1000, -800), "IMG_NORM", uv)
        if img_norm: links.new(img_norm.outputs[0], std.inputs['Normal'])

        # Cavity
        dirt = nodes.new('OctaneDirtTexture')
        dirt.label = "SKIN_DIRT"
        dirt.location = (0, 300)
        dirt.inputs['Strength'].default_value = props.cavity_strength
        
        return {'FINISHED'}

# ------------------------------------------------------------------------
#   UI PANEL
# ------------------------------------------------------------------------

class OCTANE_PT_ProSkinPanel(bpy.types.Panel):
    bl_label = "Octane Pro Skin (Smart Detect)"
    bl_idname = "OCTANE_PT_pro_skin_v13"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Octane Skin"

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        if not obj: return

        box = layout.box()
        box.label(text="Select Material Slot:", icon='MATERIAL')
        row = box.row()
        row.template_list("MATERIAL_UL_matslots", "", obj, "material_slots", obj, "active_material_index", rows=4)
        
        mat = obj.active_material
        if not mat: return
        props = mat.octane_skin

        layout.separator()
        box = layout.box()
        row = box.row()
        row.label(text=f"Textures: {mat.name}", icon='IMAGE_DATA')
        row.operator("octane.smart_detect", text="Auto-Detect", icon='VIEWZOOM')
        
        box.prop(props, "tex_diffuse")
        box.prop(props, "tex_specular")
        box.prop(props, "tex_roughness")
        box.prop(props, "tex_normal")
        box.prop(props, "tex_sss")
        box.prop(props, "tex_disp")
        
        layout.separator()
        layout.operator("octane.build_skin_v13", text="Build Standard Surface", icon='SHADING_RENDERED')
        
        layout.separator()
        box = layout.box()
        box.label(text="Real-Time Tweaks", icon='PREFERENCES')
        col = box.column(align=True)
        col.prop(props, "alb_bright", slider=True)
        col.prop(props, "sss_weight", slider=True)
        col.prop(props, "sss_scale", text="SSS Depth")
        col.prop(props, "use_dual_lobe")
        if props.use_dual_lobe:
            col.prop(props, "coat_roughness", slider=True)
        col.prop(props, "spec_anisotropy", slider=True)
        col.prop(props, "cavity_strength", slider=True)

classes = (OCTANE_SKIN_MaterialProps, OCTANE_OT_SmartDetect, OCTANE_OT_BuildSkin, OCTANE_PT_ProSkinPanel)

def register():
    for cls in classes: bpy.utils.register_class(cls)
    bpy.types.Material.octane_skin = bpy.props.PointerProperty(type=OCTANE_SKIN_MaterialProps)

def unregister():
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
    del bpy.types.Material.octane_skin

if __name__ == "__main__":
    register()