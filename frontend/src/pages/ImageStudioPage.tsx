import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Upload, Image as ImageIcon, Wand2, Download, X, Loader2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

type ImageStudioPageProps = {
  isActive: boolean;
};

const ImageStudioPage: React.FC<ImageStudioPageProps> = ({ isActive }) => {
  const { token } = useAuth();
  const [prompt, setPrompt] = useState('');
  const [selectedImage, setSelectedImage] = useState<string | null>(null);
  const [generatedImages, setGeneratedImages] = useState<string[]>([]);
  const [imageVersions, setImageVersions] = useState<Record<string, number>>({});
  const [generating, setGenerating] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([]);
  const hasFetchedGalleryRef = useRef(false);

  useEffect(() => {
    if (!isActive || hasFetchedGalleryRef.current) return;
    hasFetchedGalleryRef.current = true;
    fetchGallery();
  }, [isActive]);

  const getImageUrl = (path: string) => {
    const filename = path.split(/[\\/]/).pop();
    if (!filename) return '';
    const qs = new URLSearchParams();
    const version = imageVersions[path];
    if (typeof version === 'number') qs.set('v', String(version));
    if (token) qs.set('token', token);
    const query = qs.toString();
    return `/api/images/image/${filename}${query ? `?${query}` : ''}`;
  };

  const fetchGallery = async () => {
    try {
      const res = await axios.get('/api/images/api/gallery');
      const seen = new Set<string>();
      const unique: string[] = [];
      for (const p of res.data as string[]) {
        if (!seen.has(p)) {
          seen.add(p);
          unique.push(p);
        }
      }
      setGeneratedImages(unique);
    } catch (err) {
      console.error("Failed to fetch gallery", err);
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
        setUploadedFiles(prev => [...prev, res.data.filepath]);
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
        model_name: "google/gemini-3-pro-image-preview"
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
        return Array.from(new Set(merged));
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
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Describe your image or edits..."
                className="w-full h-32 px-4 py-3 border rounded-lg focus:ring-2 focus:ring-purple-500 outline-none resize-none"
              />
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
                  <div key={idx} className="relative aspect-square bg-gray-50 rounded-lg overflow-hidden border border-gray-100 group">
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
