import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Upload, Image as ImageIcon, Wand2, Download, X, Loader2, Trash2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

type ImageStudioPageProps = {
  isActive: boolean;
};

const ImageStudioPage: React.FC<ImageStudioPageProps> = ({ isActive }) => {
  const { token } = useAuth();
  const [prompt, setPrompt] = useState('');
  const aspectRatioOptions = ['1:1', '2:3', '3:2', '3:4', '4:3', '4:5', '5:4', '9:16', '16:9', '21:9'] as const;
  const [aspectRatio, setAspectRatio] = useState<(typeof aspectRatioOptions)[number]>('1:1');
  const [imageModelName, setImageModelName] = useState<'google/gemini-3-pro-image-preview' | 'google/gemini-2.5-flash-image'>(
    'google/gemini-3-pro-image-preview'
  );
  const [selectedImage, setSelectedImage] = useState<string | null>(null);
  const [generatedImages, setGeneratedImages] = useState<string[]>([]);
  const [imageVersions, setImageVersions] = useState<Record<string, number>>({});
  const [generating, setGenerating] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([]);
  const hasFetchedGalleryRef = useRef(false);
  const promptRef = useRef<HTMLTextAreaElement | null>(null);

  const promptPresets = [
    {
      id: 'compose',
      title: '图片合成',
      template:
        'Create a new image by combining the elements from the provided images. Take\n' +
        'the [element from image 1] and place it with/on the [element from image 2].\n' +
        'The final image should be a [description of the final scene].',
    },
    {
      id: 'inpaint',
      title: '局部修改重绘',
      template:
        'Using the provided image, change only the [specific element] to [new\n' +
        'element/description]. Keep everything else in the image exactly the same,\n' +
        'preserving the original style, lighting, and composition.',
    },
    {
      id: 'product_scene',
      title: '配件图生成产品场景图',
      template:
        'Using the provided image, this provided image is a [product type]. Please provide a suitable application scenario image for it.',
    },
  ] as const;

  useEffect(() => {
    if (!isActive || hasFetchedGalleryRef.current) return;
    hasFetchedGalleryRef.current = true;
    try {
      const cached = localStorage.getItem('image_studio_gallery');
      if (cached) {
        const parsed = JSON.parse(cached);
        if (Array.isArray(parsed)) {
          setGeneratedImages(getUniqueImagesByFilename(parsed));
        }
      }
    } catch {}
    fetchGallery();
  }, [isActive]);

  const getImageFilename = (path: string) => {
    const tail = (path || '').split(/[\\/]/).pop() || '';
    return tail.split('?')[0].split('#')[0];
  };

  const getUniqueImagesByFilename = (paths: string[]) => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const p of paths) {
      const name = getImageFilename(p);
      if (!name) continue;
      if (seen.has(name)) continue;
      seen.add(name);
      out.push(p);
    }
    return out;
  };

  const getImageUrl = (path: string) => {
    const filename = getImageFilename(path);
    if (!filename) return '';
    const qs = new URLSearchParams();
    const version = imageVersions[path];
    if (typeof version === 'number') qs.set('v', String(version));
    const query = qs.toString();
    return `/api/images/image/${filename}${query ? `?${query}` : ''}`;
  };

  const fetchGallery = async () => {
    try {
      const res = await axios.get('/api/images/api/gallery');
      const data = Array.isArray(res.data) ? (res.data as string[]) : null;
      if (data) {
        const unique = getUniqueImagesByFilename(data);
        setGeneratedImages(unique);
        try {
          localStorage.setItem('image_studio_gallery', JSON.stringify(unique));
        } catch {}
        return;
      }
      try {
        const cached = localStorage.getItem('image_studio_gallery');
        if (cached) {
          const parsed = JSON.parse(cached);
          if (Array.isArray(parsed)) {
            setGeneratedImages(getUniqueImagesByFilename(parsed));
          }
        }
      } catch {}
    } catch (err) {
      console.error("Failed to fetch gallery", err);
      try {
        const cached = localStorage.getItem('image_studio_gallery');
        if (cached) {
          const parsed = JSON.parse(cached);
          if (Array.isArray(parsed)) {
            setGeneratedImages(getUniqueImagesByFilename(parsed));
          }
        }
      } catch {}
    }
  };

  const handleDeleteImage = async (imgPath: string) => {
    const filename = getImageFilename(imgPath);
    if (!filename) return;
    if (!confirm("Are you sure you want to delete this image?")) return;
    try {
      await axios.delete('/api/images/delete', { params: { filename } });
      setGeneratedImages(prev => {
        const next = prev.filter(p => getImageFilename(p) !== filename);
        try {
          localStorage.setItem('image_studio_gallery', JSON.stringify(getUniqueImagesByFilename(next)));
        } catch {}
        return next;
      });
      setUploadedFiles(prev => prev.filter(p => getImageFilename(p) !== filename));
      if (selectedImage && getImageFilename(selectedImage) === filename) {
        setSelectedImage(null);
      }
      await fetchGallery();
    } catch (err: any) {
      console.error("Failed to delete image", err);
      alert(err.response?.data?.detail || err.message || "Failed to delete image");
    }
  };

  // Handle File Upload
  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const formData = new FormData();
      // Only support single file upload via this simple input for now, but backend supports multiple calls
      formData.append('file', e.target.files[0]);

      try {
        const headers: Record<string, string> = {};
        if (token) headers.Authorization = `Bearer ${token}`;
        const res = await axios.post('/api/images/upload', formData, { headers });
        setUploadedFiles(prev => getUniqueImagesByFilename([...prev, res.data.filepath]));
      } catch (err: any) {
        console.error("Upload failed", err);
        alert(err.response?.data?.detail || err.message || "Upload failed");
      }
    }
  };

  const handleGenerate = async () => {
    if (!prompt) return;
    setGenerating(true);

    try {
      // Prepare inputs
      const inputs = [...uploadedFiles];
      if (selectedImage) {
        inputs.push(selectedImage);
      }

      const res = await axios.post('/api/images/generate', {
        prompt,
        input_images: inputs,
        model_name: imageModelName,
        aspect_ratio: aspectRatio
      });

      const newImages = res.data.images;
      // Add to gallery
      const now = Date.now();
      setImageVersions(prev => {
        const next = { ...prev };
        for (const p of newImages) {
          next[p] = now;
        }
        return next;
      });
        setGeneratedImages(prev => {
          const merged = [...newImages, ...prev];
          return getUniqueImagesByFilename(merged);
        });
      
      // Clear inputs? Maybe keep them for iteration
    } catch (err: any) {
      console.error("Generation failed", err);
      alert(`Generation failed: ${err.response?.data?.detail || err.message}`);
    } finally {
      setGenerating(false);
    }
  };

  // Helper to get image URL (proxied)
  // Removed duplicate definition
  // const getImageUrl = (path: string) => { ... } is already defined above

  return isActive ? (
    <div className="max-w-7xl mx-auto h-[calc(100vh-8rem)] flex flex-col">
      <div className="mb-6 flex justify-between items-end">
        <div>
           <h2 className="text-2xl font-bold text-gray-800 flex items-center gap-2">
             <Wand2 className="text-purple-600" /> Image Studio
           </h2>
           <p className="text-gray-500">Generate, Edit, and Compose images with AI</p>
        </div>
      </div>

      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-6 min-h-0">
        
        {/* Left Panel: Controls */}
        <div className="lg:col-span-4 bg-white rounded-xl shadow-sm border border-gray-100 flex flex-col overflow-hidden">
          <div className="p-6 space-y-6 overflow-y-auto flex-1">
            
            {/* Selected Base Image */}
            {selectedImage && (
              <div className="p-4 bg-purple-50 rounded-lg border border-purple-100 relative group">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-bold text-purple-700 uppercase">Base Image for Editing</span>
                  <button 
                    onClick={() => setSelectedImage(null)}
                    className="p-1 hover:bg-purple-200 rounded-full transition-colors"
                  >
                    <X size={14} className="text-purple-700" />
                  </button>
                </div>
                <img 
                  src={getImageUrl(selectedImage)} 
                  alt="Base" 
                  className="w-full h-32 object-cover rounded-md border border-purple-200"
                />
              </div>
            )}

            {/* Prompt */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Prompt</label>
              <textarea
                ref={promptRef}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Describe your image or edits..."
                className="w-full h-32 px-4 py-3 border rounded-lg focus:ring-2 focus:ring-purple-500 outline-none resize-none"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Aspect Ratio</label>
              <select
                value={aspectRatio}
                onChange={(e) => setAspectRatio(e.target.value as (typeof aspectRatioOptions)[number])}
                className="w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-purple-500 outline-none bg-white"
              >
                {aspectRatioOptions.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Image Generation Model</label>
              <select
                value={imageModelName}
                onChange={(e) =>
                  setImageModelName(e.target.value as 'google/gemini-3-pro-image-preview' | 'google/gemini-2.5-flash-image')
                }
                className="w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-purple-500 outline-none bg-white"
              >
                <option value="google/gemini-3-pro-image-preview">google/gemini-3-pro-image-preview</option>
                <option value="google/gemini-2.5-flash-image">google/gemini-2.5-flash-image</option>
              </select>
            </div>

            <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
              <div className="flex items-center justify-between mb-3">
                <div className="text-sm font-medium text-gray-700">预设 Prompt</div>
                <button
                  type="button"
                  onClick={() => setPrompt('')}
                  className="text-xs px-2 py-1 rounded border bg-white hover:bg-gray-50"
                >
                  清空
                </button>
              </div>
              <div className="grid grid-cols-1 gap-2">
                {promptPresets.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      setPrompt(p.template);
                      requestAnimationFrame(() => promptRef.current?.focus());
                    }}
                    className="text-left px-3 py-2 rounded-lg border bg-white hover:bg-purple-50 hover:border-purple-200 transition-colors"
                  >
                    <div className="text-sm font-medium text-gray-800">{p.title}</div>
                    <div className="text-xs text-gray-500 mt-0.5 line-clamp-2">{p.template}</div>
                  </button>
                ))}
              </div>
            </div>

            {/* Upload */}
            <div>
               <label className="block text-sm font-medium text-gray-700 mb-2">Additional Inputs</label>
               <div className="flex items-center gap-2">
                 <label className="flex-1 cursor-pointer flex items-center justify-center gap-2 px-4 py-3 border-2 border-dashed border-gray-300 rounded-lg hover:border-purple-500 hover:bg-purple-50 transition-all text-gray-500 hover:text-purple-600">
                   <Upload size={18} />
                   <span className="text-sm font-medium">Upload Image</span>
                   <input type="file" className="hidden" onChange={handleUpload} accept="image/*" />
                 </label>
               </div>
               {/* Uploaded List */}
               {uploadedFiles.length > 0 && (
                 <div className="mt-2 flex flex-wrap gap-2">
                   {uploadedFiles.map((file, i) => (
                     <div key={i} className="relative w-16 h-16 rounded overflow-hidden border">
                       <img src={getImageUrl(file)} className="w-full h-full object-cover" />
                     </div>
                   ))}
                 </div>
               )}
            </div>
          </div>

          <div className="p-6 border-t bg-gray-50">
            <button
              onClick={handleGenerate}
              disabled={generating || !prompt}
              className={`w-full flex items-center justify-center gap-2 py-3 rounded-lg text-white font-bold text-lg shadow-lg transition-all ${
                generating 
                  ? 'bg-purple-400 cursor-not-allowed' 
                  : 'bg-gradient-to-r from-purple-600 to-blue-600 hover:from-purple-700 hover:to-blue-700 hover:shadow-xl'
              }`}
            >
              {generating ? <Loader2 className="animate-spin" /> : <Wand2 size={20} />}
              {generating ? 'Generating...' : 'Generate'}
            </button>
          </div>
        </div>

        {/* Right Panel: Gallery */}
        <div className="lg:col-span-8 bg-white rounded-xl shadow-sm border border-gray-100 p-6 overflow-hidden flex flex-col">
          <h3 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
            <ImageIcon className="w-4 h-4" /> Gallery
          </h3>
          
          <div className="flex-1 overflow-y-auto pr-2">
            {generatedImages.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-gray-400">
                <ImageIcon size={48} className="mb-4 opacity-20" />
                <p>No images generated yet</p>
              </div>
            ) : (
              <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
                {generatedImages.map((img, idx) => (
                  <div key={getImageFilename(img) || `${img}-${idx}`} className="relative aspect-square bg-gray-50 rounded-lg overflow-hidden border border-gray-100 group">
                    <img 
                      src={getImageUrl(img)}
                      alt={`Gallery ${idx}`}
                      className="w-full h-full object-cover"
                    />
                    <div className="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-2">
                      <button 
                        onClick={() => setSelectedImage(img)}
                        className="p-2 bg-white rounded-full text-purple-600 hover:bg-purple-50 transition-colors"
                        title="Use as Input"
                      >
                        <Wand2 size={18} />
                      </button>
                      <a 
                        href={getImageUrl(img)}
                        download
                        className="p-2 bg-white rounded-full text-blue-600 hover:bg-blue-50 transition-colors"
                        title="Download"
                      >
                        <Download size={18} />
                      </a>
                      <button
                        onClick={() => handleDeleteImage(img)}
                        className="p-2 bg-white rounded-full text-red-600 hover:bg-red-50 transition-colors"
                        title="Delete"
                      >
                        <Trash2 size={18} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

      </div>
    </div>
  ) : null;
};

export default ImageStudioPage;
