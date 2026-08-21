import { useState } from 'react';
import { fetchEventSource } from '@microsoft/fetch-event-source';
import ReactMarkdown from 'react-markdown';
import './App.css';

export default function AutoArchitectUI() {
  const [userInput, setUserInput] = useState('');
  const [status, setStatus] = useState('Idle');
  const [currentNode, setCurrentNode] = useState(null);
  const [markdownOutput, setMarkdownOutput] = useState('');
  const [isGenerating, setIsGenerating] = useState(false);
  
  // In a production app, generate a unique UUID when the component mounts
  const threadId = "session-architect-1"; 

  const triggerPipeline = async (reviews = null) => {
    setIsGenerating(true);
    setStatus(reviews ? 'Analyzing Blast Radius...' : 'Initializing pipeline...');
    
    try {
      // Connect to the FastAPI SSE stream
      // We assume FastAPI is running on the same host, and we setup a proxy in Vite or the server serves the static files directly.
      await fetchEventSource('/api/generate-prd', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          user_input: userInput,
          thread_id: threadId,
          reviews: reviews
        }),
        onmessage(event) {
          const data = JSON.parse(event.data);
          setCurrentNode(data.node);
          setStatus(data.message);

          // Render the final document when the graph completes
          if (data.is_complete) {
            setMarkdownOutput(data.markdown);
            setIsGenerating(false);
          }
        },
        onerror(err) {
          console.error("Stream failed:", err);
          setStatus("Error generating document.");
          setIsGenerating(false);
          throw err; // Stops the fetchEventSource from endlessly retrying
        }
      });
    } catch (e) {
        console.error("Request failed", e);
        setIsGenerating(false);
    }
  };

  const handleSimulateReview = () => {
    // Simulating a user clicking on a block and requesting a change
    const simulatedReview = [{ target_id: "block_db_schema", comment: "Switch database to DynamoDB for sub-10ms latency." }];
    triggerPipeline(simulatedReview);
  };

  return (
    <div style={{ maxWidth: '900px', margin: '40px auto', fontFamily: 'system-ui, sans-serif' }}>
      <h2>AutoArchitect PRD/HLD Agent</h2>
      
      <textarea 
        rows={4} 
        style={{ width: '100%', padding: '12px', fontSize: '16px', color: 'black' }}
        placeholder="Enter your system idea (e.g., A real-time chat application using WebSockets...)"
        value={userInput}
        onChange={(e) => setUserInput(e.target.value)}
      />
      
      <div style={{ display: 'flex', gap: '15px', marginTop: '15px' }}>
        <button 
          onClick={() => triggerPipeline(null)} 
          disabled={isGenerating || !userInput}
          style={{ padding: '10px 20px', cursor: 'pointer' }}
        >
          {isGenerating && !markdownOutput ? 'Generating...' : 'Start Architecture Design'}
        </button>
        
        <button 
          onClick={handleSimulateReview} 
          disabled={isGenerating || !markdownOutput}
          style={{ padding: '10px 20px', cursor: 'pointer', background: '#e0e0e0', color: 'black' }}
        >
          Simulate User Review (Trigger Blast Radius)
        </button>
      </div>

      {isGenerating && (
        <div style={{ marginTop: '25px', padding: '15px', background: '#f5f5f5', color: '#333', borderLeft: '4px solid #007bff' }}>
          <strong>Active Agent Node:</strong> <span style={{ textTransform: 'capitalize' }}>{currentNode || 'Waking up...'}</span> <br/>
          <span style={{ color: '#555', fontSize: '14px' }}>{status}</span>
        </div>
      )}

      {markdownOutput && (
        <div style={{ marginTop: '40px', textAlign: 'left' }}>
          <h3>Compiled Output:</h3>
          <div style={{ background: '#1e1e1e', color: '#d4d4d4', padding: '20px', overflowX: 'auto', borderRadius: '6px' }}>
            <ReactMarkdown>{markdownOutput}</ReactMarkdown>
          </div>
        </div>
      )}
    </div>
  );
}
