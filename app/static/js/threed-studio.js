/* ==========================================================================
   CIEL 3D MODEL STUDIO — THREE.JS WEBGL VIEWPORT & CONTROLS
   Pure client-side WebGL interactive 3D inspection, material shading,
   and procedural mesh integration.
   Option 1: 360° Volumetric Mesh Bridge
   Option 3: Local AI Depth Sculpting
   ========================================================================== */

(function () {
  'use strict';

  let scene, camera, renderer, controls;
  let currentMeshGroup = null;
  let currentMaterialType = 'runic-gold';
  let isWireframe = false;
  let isAutoRotate = true;
  let showGrid = true;
  let gridHelper = null;
  let currentModelData = null;
  let currentImageB64 = '';
  let isInitialized = false;

  function byId(id) {
    return document.getElementById(id);
  }

  function init3DStudio() {
    const canvas = byId('threed-canvas');
    const container = byId('threed-canvas-container');
    if (!canvas || !container) return;

    if (isInitialized) {
      onWindowResize();
      return;
    }
    isInitialized = true;

    // 1. Scene & Background
    scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x060913, 0.03);

    // 2. Camera & Dimension Clamping
    const width = Math.max(container.clientWidth || 0, 600);
    const height = Math.max(container.clientHeight || 0, 420);
    camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 1000);
    camera.position.set(0, 1.6, 4.0);

    // 3. WebGL Renderer
    renderer = new THREE.WebGLRenderer({
      canvas: canvas,
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(width, height);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.25;

    // 4. OrbitControls
    if (typeof THREE.OrbitControls !== 'undefined') {
      controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.enableDamping = true;
      controls.dampingFactor = 0.06;
      controls.maxDistance = 40;
      controls.minDistance = 0.4;
      controls.autoRotate = isAutoRotate;
      controls.autoRotateSpeed = 2.2;
      controls.target.set(0, 0, 0);
    }

    // 5. Studio Lighting Setup
    const hemiLight = new THREE.HemisphereLight(0x67e8f9, 0x060913, 1.1);
    scene.add(hemiLight);

    const ambientLight = new THREE.AmbientLight(0x334155, 1.4);
    scene.add(ambientLight);

    // Key Light (Warm gold)
    const keyLight = new THREE.DirectionalLight(0xf6c453, 2.2);
    keyLight.position.set(6, 10, 6);
    scene.add(keyLight);

    // Fill Light (Cool cyan)
    const fillLight = new THREE.DirectionalLight(0x67e8f9, 1.8);
    fillLight.position.set(-6, 5, -5);
    scene.add(fillLight);

    // Rim Light (Deep violet)
    const rimLight = new THREE.DirectionalLight(0xa855f7, 1.6);
    rimLight.position.set(0, -6, -6);
    scene.add(rimLight);

    // 6. Tensura Glowing Floor Grid
    gridHelper = new THREE.GridHelper(14, 28, 0xf6c453, 0x1e293b);
    gridHelper.position.y = -1.2;
    scene.add(gridHelper);

    // 7. Instant Initial Placeholder Mesh
    createImmediatePlaceholder();

    // 8. Event Handlers & Resize
    window.addEventListener('resize', onWindowResize);
    setup3DControls();

    // 9. Animation Loop
    animate();

    // 10. Generate initial preset
    const presetSelect = byId('threed-preset-select');
    const initialPreset = presetSelect ? presetSelect.value : 'octagram';
    generateModel(initialPreset);
  }

  function createImmediatePlaceholder() {
    const geo = new THREE.OctahedronGeometry(1.2, 1);
    const mat = getActiveMaterial();
    const mesh = new THREE.Mesh(geo, mat);
    const group = new THREE.Group();
    group.add(mesh);
    displayMeshGroup(group, {
      name: 'Tensura Mana Crystal',
      vertices_count: geo.attributes.position.count,
      faces_count: geo.index ? geo.index.count / 3 : 32,
      bounds: [1.4, 2.4, 1.4]
    });
  }

  function onWindowResize() {
    const container = byId('threed-canvas-container');
    if (!container || !renderer || !camera) return;
    const width = Math.max(container.clientWidth || 0, 600);
    const height = Math.max(container.clientHeight || 0, 420);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height);
  }

  function animate() {
    requestAnimationFrame(animate);
    if (controls) controls.update();
    if (renderer && scene && camera) {
      renderer.render(scene, camera);
    }
  }

  function getActiveMaterial() {
    let mat;
    if (currentMaterialType === 'runic-gold') {
      mat = new THREE.MeshStandardMaterial({
        color: 0xf6c453,
        roughness: 0.28,
        metalness: 0.88,
        wireframe: isWireframe,
        side: THREE.DoubleSide
      });
    } else if (currentMaterialType === 'hologram-cyan') {
      mat = new THREE.MeshStandardMaterial({
        color: 0x67e8f9,
        roughness: 0.2,
        metalness: 0.35,
        wireframe: isWireframe,
        transparent: true,
        opacity: 0.88,
        side: THREE.DoubleSide
      });
    } else if (currentMaterialType === 'cyber-chrome') {
      mat = new THREE.MeshStandardMaterial({
        color: 0xf1f5f9,
        roughness: 0.12,
        metalness: 0.98,
        wireframe: isWireframe,
        side: THREE.DoubleSide
      });
    } else { // clay-studio
      mat = new THREE.MeshLambertMaterial({
        color: 0x94a3b8,
        wireframe: isWireframe,
        side: THREE.DoubleSide
      });
    }
    return mat;
  }

  function updateMeshMaterials() {
    if (!currentMeshGroup) return;
    const mat = getActiveMaterial();
    currentMeshGroup.traverse((child) => {
      if (child.isMesh) {
        child.material = mat;
      }
    });
  }

  function loadObjFromUrl(objUrl, meta) {
    if (typeof THREE.OBJLoader === 'undefined') {
      console.warn('OBJLoader not loaded yet');
      return;
    }
    const loader = new THREE.OBJLoader();
    loader.load(
      objUrl,
      (obj) => {
        displayMeshGroup(obj, meta);
      },
      undefined,
      (err) => {
        console.error('Error loading 3D OBJ:', err);
        if (typeof showToast === 'function') showToast('Failed to load 3D mesh: ' + err, 'error');
      }
    );
  }

  function displayMeshGroup(group, meta) {
    if (currentMeshGroup) scene.remove(currentMeshGroup);
    currentMeshGroup = group;

    // Apply active material
    const mat = getActiveMaterial();
    currentMeshGroup.traverse((child) => {
      if (child.isMesh) {
        child.material = mat;
        if (child.geometry) child.geometry.computeVertexNormals();
      }
    });

    // Compute bounding box and normalize scale
    const box = new THREE.Box3().setFromObject(currentMeshGroup);
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 0.5);

    currentMeshGroup.position.sub(center); // Center to origin
    if (gridHelper) {
      gridHelper.position.y = -size.y * 0.5 - 0.15;
    }

    scene.add(currentMeshGroup);

    // Smooth camera placement
    if (controls) {
      controls.target.set(0, 0, 0);
      camera.position.set(0, Math.max(maxDim * 0.7, 1.2), Math.max(maxDim * 1.8, 3.2));
      camera.lookAt(0, 0, 0);
      controls.update();
    }

    // Update metrics UI
    if (meta) {
      currentModelData = meta;
      const nameEl = byId('threed-metric-name');
      const vertsEl = byId('threed-metric-verts');
      const facesEl = byId('threed-metric-faces');
      const boundsEl = byId('threed-metric-bounds');
      const dlObjBtn = byId('btn-threed-dl-obj');
      const dlStlBtn = byId('btn-threed-dl-stl');
      const dlGlbBtn = byId('btn-threed-dl-glb');

      if (nameEl) nameEl.textContent = meta.name || 'Custom 3D Model';
      if (vertsEl) vertsEl.textContent = (meta.vertices_count || 0).toLocaleString();
      if (facesEl) facesEl.textContent = (meta.faces_count || 0).toLocaleString();
      if (boundsEl && meta.bounds) boundsEl.textContent = meta.bounds.join(' × ');

      if (dlObjBtn && meta.obj_url) {
        dlObjBtn.onclick = () => window.open(meta.obj_url, '_blank');
      }
      if (dlStlBtn && meta.stl_url) {
        dlStlBtn.onclick = () => window.open(meta.stl_url, '_blank');
      }
      if (dlGlbBtn) {
        if (meta.glb_url) {
          dlGlbBtn.style.display = 'inline-flex';
          dlGlbBtn.onclick = () => window.open(meta.glb_url, '_blank');
        } else {
          dlGlbBtn.style.display = 'none';
        }
      }
    }
  }

  async function generateModel(preset) {
    const presetSelect = byId('threed-preset-select');
    const promptInput = byId('threed-prompt-input');
    const scaleSlider = byId('threed-scale-slider');
    const complexitySlider = byId('threed-complexity-slider');
    const overlay = byId('threed-loading-overlay');

    preset = preset || (presetSelect ? presetSelect.value : 'crystal');
    const prompt = promptInput ? promptInput.value : '';
    const scale = scaleSlider ? parseFloat(scaleSlider.value) : 1.0;
    const complexity = complexitySlider ? parseInt(complexitySlider.value) : 6;

    const reliefStyleSelect = byId('threed-relief-style-select');
    const pedestalCheck = byId('threed-pedestal-check');

    const params = {
      scale: scale,
      facets: complexity,
      teeth: complexity,
      twists: Math.max(2, Math.floor(complexity / 3)),
      resolution: Math.max(48, Math.min(96, complexity * 8)),
      depth: 0.35 * scale,
      thickness: 0.45 * scale,
      style: reliefStyleSelect ? reliefStyleSelect.value : 'medallion',
      pedestal: pedestalCheck ? pedestalCheck.checked : true
    };

    if (overlay) overlay.style.display = 'flex';

    try {
      const res = await fetch('/api/3d/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          preset: preset,
          prompt: prompt,
          params: params,
          image_b64: currentImageB64
        })
      });
      const data = await res.json();
      if (overlay) overlay.style.display = 'none';

      if (data.status === 'success' && data.obj_url) {
        loadObjFromUrl(data.obj_url, data);
        if (typeof showToast === 'function') {
          showToast(`3D ${data.name} generated in ${data.duration_ms}ms!`, 'success');
        }
      } else {
        if (typeof showToast === 'function') {
          showToast('Generation failed: ' + (data.message || 'Unknown error'), 'error');
        }
      }
    } catch (e) {
      if (overlay) overlay.style.display = 'none';
      if (typeof showToast === 'function') showToast('3D generation error: ' + e, 'error');
    }
  }

  function setup3DControls() {
    const scaleSlider = byId('threed-scale-slider');
    const complexitySlider = byId('threed-complexity-slider');
    const presetSelect = byId('threed-preset-select');

    if (scaleSlider) {
      scaleSlider.addEventListener('input', (e) => {
        const valEl = byId('threed-scale-val');
        if (valEl) valEl.textContent = e.target.value + '×';
      });
    }

    if (complexitySlider) {
      complexitySlider.addEventListener('input', (e) => {
        const valEl = byId('threed-complexity-val');
        if (valEl) valEl.textContent = e.target.value;
      });
    }

    function updateImageSectionVisibility(val) {
      const imgSec = byId('threed-image-section');
      const badge = byId('threed-image-mode-badge');
      const reliefStyles = byId('threed-relief-styles');
      const volOptions = byId('threed-volumetric-options');

      if (val === 'volumetric') {
        if (imgSec) imgSec.style.display = 'block';
        if (badge) {
          badge.textContent = 'Option 1: 360° Volumetric Figurine';
          badge.style.background = 'rgba(56, 189, 248, 0.15)';
          badge.style.color = '#38bdf8';
        }
        if (volOptions) volOptions.style.display = 'block';
        if (reliefStyles) reliefStyles.style.display = 'none';
      } else if (val === 'relief') {
        if (imgSec) imgSec.style.display = 'block';
        if (badge) {
          badge.textContent = 'Option 3: AI Depth Sculpt';
          badge.style.background = 'rgba(246, 196, 83, 0.15)';
          badge.style.color = '#f6c453';
        }
        if (volOptions) volOptions.style.display = 'none';
        if (reliefStyles) reliefStyles.style.display = 'block';
      } else {
        if (imgSec) imgSec.style.display = 'none';
      }
    }

    if (presetSelect) {
      presetSelect.addEventListener('change', (e) => {
        const val = e.target.value;
        updateImageSectionVisibility(val);
        // Instant live viewport update upon dropdown selection change!
        generateModel(val);
      });
      updateImageSectionVisibility(presetSelect.value);
    }

    // Quick Samples Click Handlers
    document.querySelectorAll('.threed-sample-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const sampleType = btn.dataset.sample;
        const presetVal = (presetSelect && ['volumetric', 'relief'].includes(presetSelect.value)) ? presetSelect.value : 'volumetric';
        if (presetSelect && presetSelect.value !== presetVal) {
          presetSelect.value = presetVal;
          updateImageSectionVisibility(presetVal);
        }
        currentImageB64 = ''; // Clears custom upload to trigger high-quality procedural concept
        const preview = byId('threed-img-preview');
        const promptEl = byId('threed-drop-prompt');
        if (preview) preview.style.display = 'none';
        if (promptEl) promptEl.style.display = 'block';
        generateModel(presetVal);
        if (typeof showToast === 'function') {
          showToast(`Reconstructing 3D ${sampleType === 'mascot' ? 'Anime Mascot' : 'Runic Crest'}...`, 'info');
        }
      });
    });

    document.querySelectorAll('.threed-mat-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.threed-mat-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentMaterialType = btn.dataset.mat || 'runic-gold';
        updateMeshMaterials();
      });
    });

    const wireframeBtn = byId('btn-threed-wireframe');
    if (wireframeBtn) {
      wireframeBtn.addEventListener('click', () => {
        isWireframe = !isWireframe;
        wireframeBtn.classList.toggle('active', isWireframe);
        updateMeshMaterials();
      });
    }

    const autorotateBtn = byId('btn-threed-autorotate');
    if (autorotateBtn) {
      autorotateBtn.addEventListener('click', () => {
        isAutoRotate = !isAutoRotate;
        if (controls) controls.autoRotate = isAutoRotate;
        autorotateBtn.classList.toggle('active', isAutoRotate);
      });
    }

    const gridBtn = byId('btn-threed-grid');
    if (gridBtn) {
      gridBtn.addEventListener('click', () => {
        showGrid = !showGrid;
        if (gridHelper) gridHelper.visible = showGrid;
        gridBtn.classList.toggle('active', showGrid);
      });
    }

    const resetCamBtn = byId('btn-threed-reset-cam');
    if (resetCamBtn) {
      resetCamBtn.addEventListener('click', () => {
        if (controls && currentMeshGroup) {
          const box = new THREE.Box3().setFromObject(currentMeshGroup);
          const size = box.getSize(new THREE.Vector3());
          const maxDim = Math.max(size.x, size.y, size.z, 0.5);
          controls.target.set(0, 0, 0);
          camera.position.set(0, Math.max(maxDim * 0.7, 1.2), Math.max(maxDim * 1.8, 3.2));
          camera.lookAt(0, 0, 0);
          controls.update();
        }
      });
    }

    const genBtn = byId('btn-gen-threed');
    if (genBtn) {
      genBtn.addEventListener('click', () => generateModel());
    }

    const uploadBtn = byId('btn-threed-upload');
    const uploadInput = byId('threed-model-upload-input');
    if (uploadBtn && uploadInput) {
      uploadBtn.addEventListener('click', () => uploadInput.click());
      uploadInput.addEventListener('change', async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const formData = new FormData();
        formData.append('file', file);
        if (typeof showToast === 'function') showToast('Uploading and parsing 3D model...', 'info');
        try {
          const res = await fetch('/api/3d/upload', { method: 'POST', body: formData });
          const data = await res.json();
          if (data.status === 'success' && data.url) {
            loadObjFromUrl(data.url, {
              name: file.name,
              vertices_count: 'Imported',
              faces_count: 'Mesh',
              bounds: ['Custom', 'Bounds', 'Local'],
              obj_url: data.url
            });
            if (typeof showToast === 'function') showToast(`Loaded ${file.name} successfully!`, 'success');
          } else {
            if (typeof showToast === 'function') showToast('Upload failed: ' + (data.message || 'Unknown error'), 'error');
          }
        } catch (err) {
          if (typeof showToast === 'function') showToast('Error uploading model: ' + err, 'error');
        }
      });
    }

    const dropzone = byId('threed-dropzone');
    const fileInput = byId('threed-file-input');
    if (dropzone && fileInput) {
      dropzone.addEventListener('click', () => fileInput.click());
      fileInput.addEventListener('change', (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = (evt) => {
          currentImageB64 = evt.target.result;
          const preview = byId('threed-img-preview');
          const promptEl = byId('threed-drop-prompt');
          if (preview) {
            preview.src = currentImageB64;
            preview.style.display = 'block';
          }
          if (promptEl) promptEl.style.display = 'none';
        };
        reader.readAsDataURL(file);
      });
    }

    const discussBtn = byId('btn-threed-discuss');
    if (discussBtn) {
      discussBtn.addEventListener('click', () => {
        if (!currentModelData) return;
        const chatInput = byId('chat-input');
        if (chatInput) {
          chatInput.value = `I generated a 3D model (${currentModelData.name}) with ${currentModelData.vertices_count} vertices and ${currentModelData.faces_count} polygons. Could you analyze its geometry, suggest optimizations, and explain how to import it into Blender or Unreal Engine?`;
          const chatBtn = byId('nav-chat');
          if (chatBtn) chatBtn.click();
          chatInput.focus();
        }
      });
    }
  }

  // Public bridge function to load 2D artwork directly into 3D Studio
  window.loadArtInto3D = function (imageUrl, mode) {
    mode = mode || 'volumetric';
    const threedNav = byId('nav-threed');
    if (threedNav) threedNav.click();

    setTimeout(() => {
      init3DStudio();
      const presetSelect = byId('threed-preset-select');
      if (presetSelect) {
        presetSelect.value = mode;
        presetSelect.dispatchEvent(new Event('change'));
      }

      currentImageB64 = imageUrl;
      const preview = byId('threed-img-preview');
      const promptEl = byId('threed-drop-prompt');
      if (preview) {
        preview.src = imageUrl;
        preview.style.display = 'block';
      }
      if (promptEl) promptEl.style.display = 'none';

      // Auto sculpt model in viewport
      generateModel(mode);
      if (typeof showToast === 'function') {
        showToast('Artwork loaded into 3D Studio! Reconstructing geometry...', 'info');
      }
    }, 150);
  };

  window.init3DStudio = init3DStudio;
  window.resize3DStudio = onWindowResize;

  window.addEventListener('DOMContentLoaded', () => {
    const threedNav = byId('nav-threed');
    if (threedNav) {
      threedNav.addEventListener('click', () => {
        setTimeout(() => {
          init3DStudio();
          onWindowResize();
        }, 120);
      });
    }
  });
})();
