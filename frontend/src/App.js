import { useState, useEffect, useRef } from "react";
import "@/App.css";
import axios from "axios";
import { Loader2, Terminal, Download, RefreshCw, Globe, Layers, CheckCircle2, XCircle, Clock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { ScrollArea } from "@/components/ui/scroll-area";
import { toast } from "sonner";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;

function App() {
  const [url, setUrl] = useState("");
  const [depth, setDepth] = useState(2);
  const [sameDomain, setSameDomain] = useState(true);
  const [isCloning, setIsCloning] = useState(false);
  const [logs, setLogs] = useState([]);
  const [cloneId, setCloneId] = useState(null);
  const [status, setStatus] = useState(null);
  const [history, setHistory] = useState([]);
  const logsEndRef = useRef(null);

  // Fetch history on mount
  useEffect(() => {
    fetchHistory();
  }, []);

  // Auto-scroll logs
  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs]);

  // Stream clone status
  useEffect(() => {
    if (!cloneId || !isCloning) return;

    const eventSource = new EventSource(`${API}/clone/${cloneId}/stream`);

    eventSource.onmessage = (event) => {
      const data = JSON.parse(event.data);

      if (data.type === 'log') {
        setLogs(prev => [...prev, data.message]);
      } else if (data.type === 'status') {
        setStatus(data.data);
        
        if (data.data.status === 'completed') {
          setIsCloning(false);
          toast.success(`Clone completed! ${data.data.pages_crawled} pages saved.`);
          fetchHistory();
          eventSource.close();
        } else if (data.data.status === 'failed') {
          setIsCloning(false);
          toast.error(`Clone failed: ${data.data.error}`);
          eventSource.close();
        }
      }
    };

    eventSource.onerror = () => {
      eventSource.close();
      if (isCloning) {
        // Fallback to polling
        pollStatus();
      }
    };

    return () => eventSource.close();
  }, [cloneId, isCloning]);

  const pollStatus = async () => {
    if (!cloneId) return;
    
    try {
      const response = await axios.get(`${API}/clone/${cloneId}/status`);
      setStatus(response.data);
      setLogs(response.data.logs || []);
      
      if (response.data.status === 'completed') {
        setIsCloning(false);
        toast.success(`Clone completed! ${response.data.pages_crawled} pages saved.`);
        fetchHistory();
      } else if (response.data.status === 'failed') {
        setIsCloning(false);
        toast.error(`Clone failed: ${response.data.error}`);
      } else if (isCloning) {
        setTimeout(pollStatus, 1000);
      }
    } catch (error) {
      console.error('Error polling status:', error);
    }
  };

  const fetchHistory = async () => {
    try {
      const response = await axios.get(`${API}/clones`);
      setHistory(response.data);
    } catch (error) {
      console.error('Error fetching history:', error);
    }
  };

  const startClone = async () => {
    if (!url) {
      toast.error("Please enter a URL");
      return;
    }

    try {
      setIsCloning(true);
      setLogs([]);
      setStatus(null);
      
      const response = await axios.post(`${API}/clone`, {
        url,
        depth,
        same_domain_only: sameDomain
      });

      setCloneId(response.data.clone_id);
      toast.success("Clone started!");
    } catch (error) {
      setIsCloning(false);
      toast.error("Failed to start clone: " + (error.response?.data?.detail || error.message));
    }
  };

  const updateClone = async (domain, cloneUrl) => {
    try {
      setIsCloning(true);
      setLogs([]);
      setStatus(null);
      
      const response = await axios.put(`${API}/clone/${domain}/update`, {
        url: cloneUrl,
        depth: 2,
        same_domain_only: true
      });

      setCloneId(response.data.clone_id);
      toast.success("Update started!");
    } catch (error) {
      setIsCloning(false);
      toast.error("Failed to update: " + (error.response?.data?.detail || error.message));
    }
  };

  return (
    <div className="min-h-screen bg-[#0a0e14] text-[#b8bb26]">
      {/* Header */}
      <div className="border-b border-[#1a1f26] bg-[#0d1117]">
        <div className="container mx-auto px-6 py-4">
          <div className="flex items-center gap-3">
            <Terminal className="w-8 h-8 text-[#8ec07c]" />
            <div>
              <h1 className="text-2xl font-bold font-mono tracking-tight text-[#8ec07c]">
                ShuWebClone
              </h1>
              <p className="text-sm text-[#83a598] font-mono">Offline Website Cloning Tool</p>
            </div>
          </div>
        </div>
      </div>

      <div className="container mx-auto px-6 py-8">
        <div className="grid lg:grid-cols-3 gap-6">
          {/* Main Panel */}
          <div className="lg:col-span-2 space-y-6">
            {/* Clone Form */}
            <div className="bg-[#0d1117] border border-[#1a1f26] rounded-lg p-6">
              <div className="flex items-center gap-2 mb-4">
                <Globe className="w-5 h-5 text-[#8ec07c]" />
                <h2 className="text-lg font-mono font-semibold text-[#8ec07c]">Clone Configuration</h2>
              </div>
              
              <div className="space-y-4">
                <div>
                  <Label htmlFor="url" className="text-[#83a598] font-mono">Target URL</Label>
                  <Input
                    id="url"
                    data-testid="url-input"
                    type="url"
                    placeholder="https://example.com"
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    disabled={isCloning}
                    className="mt-2 bg-[#0a0e14] border-[#1a1f26] text-[#b8bb26] font-mono focus:border-[#8ec07c] focus:ring-[#8ec07c]"
                  />
                </div>

                <div>
                  <Label htmlFor="depth" className="text-[#83a598] font-mono">Crawl Depth</Label>
                  <Input
                    id="depth"
                    data-testid="depth-input"
                    type="number"
                    min="0"
                    max="10"
                    value={depth}
                    onChange={(e) => setDepth(parseInt(e.target.value))}
                    disabled={isCloning}
                    className="mt-2 bg-[#0a0e14] border-[#1a1f26] text-[#b8bb26] font-mono focus:border-[#8ec07c] focus:ring-[#8ec07c]"
                  />
                  <p className="text-xs text-[#5b6268] font-mono mt-1">Max depth: 10 (0 = only start page)</p>
                </div>

                <div className="flex items-center space-x-2">
                  <Checkbox
                    id="same-domain"
                    data-testid="same-domain-checkbox"
                    checked={sameDomain}
                    onCheckedChange={setSameDomain}
                    disabled={isCloning}
                    className="border-[#1a1f26] data-[state=checked]:bg-[#8ec07c] data-[state=checked]:border-[#8ec07c]"
                  />
                  <Label htmlFor="same-domain" className="text-[#83a598] font-mono cursor-pointer">
                    Same domain only
                  </Label>
                </div>

                <Button
                  data-testid="start-clone-button"
                  onClick={startClone}
                  disabled={isCloning || !url}
                  className="w-full bg-[#8ec07c] hover:bg-[#a8d97c] text-[#0a0e14] font-mono font-semibold"
                >
                  {isCloning ? (
                    <>
                      <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                      Cloning...
                    </>
                  ) : (
                    <>
                      <Download className="w-4 h-4 mr-2" />
                      Start Clone
                    </>
                  )}
                </Button>
              </div>
            </div>

            {/* Status Panel */}
            {status && (
              <div className="bg-[#0d1117] border border-[#1a1f26] rounded-lg p-6">
                <div className="flex items-center justify-between mb-4">
                  <div className="flex items-center gap-2">
                    <Layers className="w-5 h-5 text-[#8ec07c]" />
                    <h2 className="text-lg font-mono font-semibold text-[#8ec07c]">Status</h2>
                  </div>
                  <div className="flex items-center gap-2">
                    {status.status === 'running' && <Loader2 className="w-4 h-4 animate-spin text-[#fabd2f]" />}
                    {status.status === 'completed' && <CheckCircle2 className="w-4 h-4 text-[#8ec07c]" />}
                    {status.status === 'failed' && <XCircle className="w-4 h-4 text-[#fb4934]" />}
                    <span className="text-sm font-mono text-[#83a598]">{status.status}</span>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div className="bg-[#0a0e14] p-3 rounded border border-[#1a1f26]">
                    <p className="text-xs text-[#5b6268] font-mono">Pages Crawled</p>
                    <p className="text-2xl font-mono font-bold text-[#8ec07c]" data-testid="pages-crawled">{status.pages_crawled}</p>
                  </div>
                  <div className="bg-[#0a0e14] p-3 rounded border border-[#1a1f26]">
                    <p className="text-xs text-[#5b6268] font-mono">Domain</p>
                    <p className="text-sm font-mono text-[#83a598] truncate" data-testid="clone-domain">{status.domain}</p>
                  </div>
                </div>

                {status.current_page && (
                  <div className="mt-4 bg-[#0a0e14] p-3 rounded border border-[#1a1f26]">
                    <p className="text-xs text-[#5b6268] font-mono mb-1">Current Page</p>
                    <p className="text-xs font-mono text-[#83a598] truncate" data-testid="current-page">{status.current_page}</p>
                  </div>
                )}

                {status.status === 'completed' && (
                  <div className="mt-4 p-4 bg-[#8ec07c]/10 border border-[#8ec07c] rounded">
                    <p className="text-sm font-mono text-[#8ec07c]">
                      Files saved to: <span className="font-bold">/Resources/{status.domain}/</span>
                    </p>
                  </div>
                )}
              </div>
            )}

            {/* Logs Panel */}
            <div className="bg-[#0d1117] border border-[#1a1f26] rounded-lg p-6">
              <div className="flex items-center gap-2 mb-4">
                <Terminal className="w-5 h-5 text-[#8ec07c]" />
                <h2 className="text-lg font-mono font-semibold text-[#8ec07c]">Console Logs</h2>
              </div>
              
              <ScrollArea className="h-96 bg-[#0a0e14] rounded border border-[#1a1f26] p-4">
                <div className="space-y-1 font-mono text-xs" data-testid="logs-container">
                  {logs.length === 0 ? (
                    <p className="text-[#5b6268]">No logs yet. Start a clone to see output...</p>
                  ) : (
                    logs.map((log, i) => (
                      <div key={i} className="text-[#83a598] leading-relaxed">
                        <span className="text-[#5b6268]">[{new Date().toLocaleTimeString()}]</span> {log}
                      </div>
                    ))
                  )}
                  <div ref={logsEndRef} />
                </div>
              </ScrollArea>
            </div>
          </div>

          {/* History Sidebar */}
          <div className="lg:col-span-1">
            <div className="bg-[#0d1117] border border-[#1a1f26] rounded-lg p-6 sticky top-6">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Clock className="w-5 h-5 text-[#8ec07c]" />
                  <h2 className="text-lg font-mono font-semibold text-[#8ec07c]">History</h2>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={fetchHistory}
                  className="text-[#83a598] hover:text-[#8ec07c] hover:bg-[#1a1f26]"
                  data-testid="refresh-history-button"
                >
                  <RefreshCw className="w-4 h-4" />
                </Button>
              </div>

              <ScrollArea className="h-[calc(100vh-200px)]">
                <div className="space-y-3" data-testid="history-list">
                  {history.length === 0 ? (
                    <p className="text-sm text-[#5b6268] font-mono">No clones yet</p>
                  ) : (
                    history.map((clone) => (
                      <div
                        key={clone.id}
                        className="bg-[#0a0e14] border border-[#1a1f26] rounded p-3 hover:border-[#8ec07c] transition-colors"
                        data-testid={`history-item-${clone.domain}`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex-1 min-w-0">
                            <p className="text-sm font-mono font-semibold text-[#8ec07c] truncate">
                              {clone.domain}
                            </p>
                            <p className="text-xs text-[#5b6268] font-mono mt-1">
                              {new Date(clone.created_at).toLocaleString()}
                            </p>
                            <div className="flex items-center gap-2 mt-2">
                              {clone.status === 'completed' && (
                                <span className="text-xs px-2 py-1 bg-[#8ec07c]/20 text-[#8ec07c] rounded font-mono">
                                  {clone.pages_crawled} pages
                                </span>
                              )}
                              {clone.status === 'running' && (
                                <span className="text-xs px-2 py-1 bg-[#fabd2f]/20 text-[#fabd2f] rounded font-mono">
                                  running
                                </span>
                              )}
                              {clone.status === 'failed' && (
                                <span className="text-xs px-2 py-1 bg-[#fb4934]/20 text-[#fb4934] rounded font-mono">
                                  failed
                                </span>
                              )}
                            </div>
                          </div>
                          {clone.status === 'completed' && (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => updateClone(clone.domain, clone.url)}
                              disabled={isCloning}
                              className="text-[#83a598] hover:text-[#8ec07c] hover:bg-[#1a1f26]"
                              data-testid={`update-button-${clone.domain}`}
                            >
                              <RefreshCw className="w-3 h-3" />
                            </Button>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </ScrollArea>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;