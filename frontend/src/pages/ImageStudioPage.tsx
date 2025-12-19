import React, { useState, useEffect } from 'react';
import axios from 'axios';
import { Upload, Image as ImageIcon, Wand2, Download, Edit2, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

const ImageStudioPage: React.FC = () => {
  const { token } = useAuth();
  const [prompt, setPrompt] = useState('');
  const [selectedImage, setSelectedImage] = useState<string | null>(null);
  const [generatedImages, setGeneratedImages] = useState<string[]>([]);
  const [imageVersions, setImageVersions] = useState<Record<string, number>>({});
  const [cacheSeed] = useState(() => Date.now());
  const [uploading, setUploading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([]);

  // Fetch gallery on mount
  useEffect(() => {
    fetchGallery();
  }, []);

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
      setUploading(true);
      const formData = new FormData();
      // Only support single file upload via this simple input for now, but backend supports multiple calls
      formData.append('file', e.target.files[0]);

      try {
        const res = await axios.post('/api/images/upload', formData, {
          headers: { 'Content-Type': 'multipart/form-data' }
        });
        setUploadedFiles(prev => [...prev, res.data.filepath]);
      } catch (err) {
        console.error("Upload failed", err);
        alert("Upload failed");
      } finally {
        setUploading(false);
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
  const getImageUrl = (path: string) => {
    // If it's an absolute path, we need to convert it to a serve-able URL
    // Our backend API serves /image/{filename}
    // We assume the filename is just the basename for simplicity if stored in root/upload
    // But our backend returns absolute paths.
    // We'll extract the filename.
    const filename = path.split(/[\\/]/).pop();
    const v = imageVersions[path] ?? cacheSeed;
    return `/api/images/image/${filename}?v=${encodeURIComponent(String(v))}`;
  };

  return (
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
                {generatedImages.map((path, idx) => (
                  <div key={idx} className="group relative rounded-lg overflow-hidden border bg-gray-50 aspect-square">
                    <img 
                      src={getImageUrl(path)} 
                      alt={`Generated ${idx}`} 
                      className="w-full h-full object-cover"
                    />
                    
                    {/* Overlay Actions */}
                    <div className="absolute inset-0 bg-black/60 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-3 backdrop-blur-sm">
                      <button 
                        onClick={() => window.open(getImageUrl(path), '_blank')}
                        className="p-2 bg-white/10 hover:bg-white/20 text-white rounded-full backdrop-blur-md"
                        title="Download/View"
                      >
                        <Download size={18} />
                      </button>
                      <button 
                        onClick={() => setSelectedImage(path)}
                        className="p-2 bg-white/10 hover:bg-white/20 text-white rounded-full backdrop-blur-md"
                        title="Edit / Use as Input"
                      >
                        <Edit2 size={18} />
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
  );
};

// Loader Component
const Loader2 = ({ className }: { className?: string }) => (
  <svg className={className} width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 12a9 9 0 1 1-6.219-8.56" />
  </svg>
);

export default ImageStudioPage;
