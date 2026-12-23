
import { useState, useRef, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import {
  MapContainer,
  TileLayer,
  ImageOverlay,
  useMap,
} from 'react-leaflet'

import 'leaflet/dist/leaflet.css'
import 'katex/dist/katex.min.css'
import './App.css'

const API_BASE = 'http://127.0.0.1:8000'
const STORAGE_KEY = 'cropagent_conversations'

function createConversation() {
  return {
    id: crypto.randomUUID(),
    title: '新对话',
    messages: [],
    updatedAt: Date.now(),
  }
}

function loadConversations() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)

    if (saved) {
      const parsed = JSON.parse(saved)

      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed
      }
    }
  } catch (error) {
    console.error('读取历史对话失败：', error)
  }

  return [createConversation()]
}

// 地图自动适应影像范围
function FitImageBounds({ bounds }) {
  const map = useMap()

  useEffect(() => {
    if (bounds) {
      map.fitBounds(bounds, {
        padding: [25, 25],
      })
    }
  }, [map, bounds])

  return null
}

// 农作物分类地图
function CropMap({ preview, opacity }) {
  const bounds = preview.bounds

  const center = [
    (bounds[0][0] + bounds[1][0]) / 2,
    (bounds[0][1] + bounds[1][1]) / 2,
  ]

  return (
    <MapContainer
      center={center}
      zoom={11}
      scrollWheelZoom={true}
      className="crop-map"
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />

      <ImageOverlay
        url={preview.image}
        bounds={bounds}
        opacity={opacity}
        zIndex={10}
      />

      <FitImageBounds bounds={bounds} />
    </MapContainer>
  )
}

function App() {
  const [conversations, setConversations] = useState(loadConversations)

  const [activeConversationId, setActiveConversationId] = useState(
    () => conversations[0]?.id
  )

  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  // 工作区状态
  const [activeView, setActiveView] = useState('chat')

  // 分类结果列表
  const [results, setResults] = useState([])
  const [selectedResult, setSelectedResult] = useState('')

  // 地图预览
  const [preview, setPreview] = useState(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState('')
  // 遥感影像上传状态
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [uploadResult, setUploadResult] = useState(null)
  // 模型分类状态
  const [segmenting, setSegmenting] = useState(false)
  const [segmentError, setSegmentError] = useState('')
  const uploadInputRef = useRef(null)

  // 图层透明度
  const [opacity, setOpacity] = useState(0.85)

  const bottomRef = useRef(null)

  const activeConversation = conversations.find(
    (item) => item.id === activeConversationId
  )

  const messages = activeConversation?.messages || []

  // 自动保存历史对话
  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations))
  }, [conversations])

  // 自动滚动到底部
  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: 'smooth',
      block: 'end',
    })
  }, [messages, isLoading])

  // 更新指定会话的消息
  function updateConversationMessages(id, newMessages) {
    setConversations((prev) =>
      prev.map((conversation) => {
        if (conversation.id !== id) return conversation

        const firstUserMessage = newMessages.find(
          (message) => message.role === 'user'
        )

        return {
          ...conversation,
          title: firstUserMessage
            ? firstUserMessage.content.slice(0, 20)
            : conversation.title,
          messages: newMessages,
          updatedAt: Date.now(),
        }
      })
    )
  }

  // 新建对话
  function handleNewChat() {
    const conversation = createConversation()

    setConversations((prev) => [conversation, ...prev])
    setActiveConversationId(conversation.id)
    setInput('')
    setActiveView('chat')
  }

  // 切换历史对话
  function handleSwitchChat(id) {
    setActiveConversationId(id)
    setInput('')
    setActiveView('chat')
  }

  // 删除历史对话
  function handleDeleteChat(e, id) {
    e.stopPropagation()

    const remaining = conversations.filter(
      (conversation) => conversation.id !== id
    )

    if (remaining.length === 0) {
      const newConversation = createConversation()
      setConversations([newConversation])
      setActiveConversationId(newConversation.id)
      return
    }

    setConversations(remaining)

    if (activeConversationId === id) {
      setActiveConversationId(remaining[0].id)
      setInput('')
    }
  }

  // 发送消息
  async function handleSubmit(e) {
    e.preventDefault()

    const content = input.trim()

    if (!content || isLoading) return

    const conversationId = activeConversationId

    const userMessage = {
      role: 'user',
      content,
    }

    const currentMessages = [
      ...messages,
      userMessage,
    ]

    updateConversationMessages(conversationId, currentMessages)

    setInput('')
    setIsLoading(true)

    try {
      const response = await fetch(
        `${API_BASE}/api/chat`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            message: content,
            conversation_id: conversationId,
          }),
        }
      )

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Agent 请求失败')
      }

      updateConversationMessages(conversationId, [
        ...currentMessages,
        {
          role: 'assistant',
          content: data.answer,
        },
      ])
    } catch (error) {
      updateConversationMessages(conversationId, [
        ...currentMessages,
        {
          role: 'assistant',
          content: `请求失败：${error.message}`,
        },
      ])
    } finally {
      setIsLoading(false)
    }
  }

  // 上传遥感影像
  async function handleUpload(e) {
    const file = e.target.files?.[0]

    // 允许重复选择同一个文件
    e.target.value = ''

    if (!file) return

    setUploadError('')
    setUploadResult(null)

    if (!file.name.toLowerCase().endsWith('.tif') &&
        !file.name.toLowerCase().endsWith('.tiff')) {
      setUploadError('目前只支持 GeoTIFF（.tif / .tiff）文件')
      return
    }

    setUploading(true)

    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await fetch(`${API_BASE}/api/upload`, {
        method: 'POST',
        body: formData,
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || '影像上传失败')
      }

      setUploadResult(data)

    } catch (error) {
      setUploadError(error.message)
    } finally {
      setUploading(false)
    }
  }
// 开始农作物分类
async function handleSegment() {
  if (!uploadResult?.upload_id || segmenting) return

  setSegmenting(true)
  setSegmentError('')

  try {
    const response = await fetch(`${API_BASE}/api/segment`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        upload_id: uploadResult.upload_id,
      }),
    })

    const data = await response.json()

    if (!response.ok) {
      throw new Error(data.detail || '农作物分类失败')
    }

    // 自动选中本次生成的分类结果
    await loadResults(data.result_filename)

    // 保持当前分类文件为本次结果
    setSelectedResult(data.result_filename)

  } catch (error) {
    setSegmentError(error.message)
  } finally {
    setSegmenting(false)
  }
}
  // 获取分类结果列表
  async function loadResults(preferredFilename = '') {
    try {
      const response = await fetch(`${API_BASE}/api/results`)

      if (!response.ok) {
        throw new Error('获取分类结果列表失败')
      }

      const data = await response.json()
      const items = data.results || []

      setResults(items)

      if (items.length > 0) {
        setSelectedResult((current) => {
          if (items.some((item) => item.filename === current)) {
            return current
          }

          const preferred = items.find(
  (item) => item.filename === preferredFilename
)

if (preferred) {
  return preferred.filename
}

const oldPreferred = items.find(
  (item) => item.filename === 'crop_prediction_agent_test.tif'
)

return oldPreferred?.filename || items[0].filename
        })
      } else {
        setSelectedResult('')
        setPreview(null)
      }
    } catch (error) {
      setPreviewError(error.message)
    }
  }

  // 进入农作物分割工作区时加载文件列表
  useEffect(() => {
    if (activeView === 'results') {
      loadResults()
    }
  }, [activeView])

  // 获取指定分类结果的地图预览
  useEffect(() => {
    if (!selectedResult || activeView !== 'results') {
      return
    }

    let cancelled = false

    async function loadPreview() {
      setPreviewLoading(true)
      setPreviewError('')
      setPreview(null)

      try {
        const response = await fetch(
          `${API_BASE}/api/results/${encodeURIComponent(selectedResult)}/preview`
        )

        const data = await response.json()

        if (!response.ok) {
          throw new Error(data.detail || '地图预览加载失败')
        }

        if (!cancelled) {
          setPreview(data)
        }
      } catch (error) {
        if (!cancelled) {
          setPreviewError(error.message)
        }
      } finally {
        if (!cancelled) {
          setPreviewLoading(false)
        }
      }
    }

    loadPreview()

    return () => {
      cancelled = true
    }
  }, [selectedResult, activeView])

  const suggestions = [
    '检索喀什地区近期 Sentinel-2 遥感影像',
    '分析新疆棉花种植区域',
    '解释 NDVI、EVI 等常用植被指数',
  ]

  return (
    <div className="app-container">

      {/* 左侧导航栏 */}
      <aside className="sidebar">

        <div className="brand">
          <div className="brand-icon">🌱</div>

          <div>
            <h2>CropAgent</h2>
            <span>Remote Sensing AI</span>
          </div>
        </div>

        <button
          className="new-chat"
          onClick={handleNewChat}
        >
          + 新建对话
        </button>

        <div className="sidebar-section">
          <p className="section-title">工作空间</p>

          <div
            className={`sidebar-item ${
              activeView === 'chat' ? 'active' : ''
            }`}
            onClick={() => setActiveView('chat')}
          >
            💬 智能体对话
          </div>

          <div className="sidebar-item">
            🛰️ 遥感影像检索
          </div>

          <div
            className={`sidebar-item ${
              activeView === 'results' ? 'active' : ''
            }`}
            onClick={() => setActiveView('results')}
          >
            🌾 农作物分割
          </div>

          <div
            className="sidebar-item"
            onClick={() => setActiveView('results')}
          >
            📊 结果分析
          </div>
        </div>

        <div className="history-section">
          <p className="section-title">历史对话</p>

          <div className="history-list">
            {conversations
              .slice()
              .sort((a, b) => b.updatedAt - a.updatedAt)
              .map((conversation) => (
                <div
                  key={conversation.id}
                  className={`history-item ${
                    activeConversationId === conversation.id
                      ? 'history-item-active'
                      : ''
                  }`}
                  onClick={() => handleSwitchChat(conversation.id)}
                  title={conversation.title}
                >
                  <span className="history-title">
                    {conversation.title}
                  </span>

                  <button
                    className="delete-chat"
                    title="删除对话"
                    onClick={(e) =>
                      handleDeleteChat(e, conversation.id)
                    }
                  >
                    ×
                  </button>
                </div>
              ))}
          </div>
        </div>

        <div className="sidebar-bottom">
          <div className="status-dot"></div>
          <span>前后端已连接 · Agent 就绪</span>
        </div>
      </aside>

      {/* 主页面 */}
      <main className="main-content">

        <header className="topbar">
          <div>
            <span className="topbar-title">
              {activeView === 'chat' ? '智能体工作台' : '农作物分类工作台'}
            </span>

            <span className="topbar-subtitle">
              {activeView === 'chat'
                ? '自然语言驱动的遥感分析'
                : '遥感分类结果地图可视化'}
            </span>
          </div>

          <div className="model-tag">
            CropAgent MVP
          </div>
        </header>

        {/* 聊天工作区 */}
        {activeView === 'chat' && (
          <>
            <section className="chat-area">

              {messages.length === 0 ? (
                <div className="welcome">
                  <div className="welcome-icon">🛰️</div>

                  <h1>你好，我是 CropAgent</h1>

                  <p>
                    你的农业遥感智能分析助手。
                    <br />
                    告诉我你的任务，我将协助你检索和分析遥感数据。
                  </p>

                  <div className="suggestion-list">
                    {suggestions.map((item) => (
                      <button
                        key={item}
                        className="suggestion"
                        onClick={() => setInput(item)}
                      >
                        <span>✦</span>
                        {item}
                        <span className="suggestion-arrow">→</span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="message-list">

                  {messages.map((message, index) => (
                    <div className="message-row" key={index}>

                      <div className="message-avatar">
                        {message.role === 'user' ? '👤' : '🌱'}
                      </div>

                      <div className="message-content">
                        <strong>
                          {message.role === 'user' ? '你' : 'CropAgent'}
                        </strong>

                        {message.role === 'assistant' ? (
                          <ReactMarkdown
                            remarkPlugins={[remarkGfm, remarkMath]}
                            rehypePlugins={[rehypeKatex]}
                          >
                            {message.content || ''}
                          </ReactMarkdown>
                        ) : (
                          <p>{message.content}</p>
                        )}
                      </div>

                    </div>
                  ))}

                  {isLoading && (
                    <div className="backend-notice">
                      CropAgent 正在分析任务，请稍候……
                    </div>
                  )}

                  <div ref={bottomRef} />
                </div>
              )}
            </section>

            <div className="input-wrapper">
              <form
                className="chat-input-box"
                onSubmit={handleSubmit}
              >
                <textarea
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="请输入遥感分析任务，例如：检索喀什地区的 Sentinel-2 影像..."
                  rows={2}
                  disabled={isLoading}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      handleSubmit(e)
                    }
                  }}
                />

                <div className="input-footer">
                  <span>CropAgent · 遥感智能体</span>

                  <button
                    type="submit"
                    disabled={!input.trim() || isLoading}
                    className="send-button"
                  >
                    {isLoading ? '思考中...' : '发送 ↑'}
                  </button>
                </div>
              </form>

              <p className="disclaimer">
                Agent 由 DeepSeek + LangGraph 驱动，遥感工具按需调用。
              </p>
            </div>
          </>
        )}

        {/* 农作物分类地图工作区 */}
        {activeView === 'results' && (
          <section className="results-workspace">
          
  {/* 遥感影像上传区域 */}
  <div className="upload-card">
    <div className="upload-card-header">
      <div>
        <h3>上传遥感影像</h3>
        <p>选择符合 Prithvi 模型输入要求的 GeoTIFF 文件</p>
      </div>

      <span className="upload-format">GeoTIFF</span>
    </div>

    <div className="upload-action">
      <input
        ref={uploadInputRef}
        type="file"
        accept=".tif,.tiff,image/tiff"
        onChange={handleUpload}
        hidden
      />

      <button
        className="upload-button"
        onClick={() => uploadInputRef.current?.click()}
        disabled={uploading}
      >
        {uploading ? '正在上传...' : '↑ 选择并上传影像'}
      </button>

      <span className="upload-hint">
        支持 .tif / .tiff，最大 100 MB
      </span>
    </div>

    {uploading && (
      <div className="upload-message">
        正在上传并检查影像，请稍候……
      </div>
    )}

    {uploadError && (
      <div className="upload-error">
        {uploadError}
      </div>
    )}

    {uploadResult && (
      <div className="upload-success">
        <h4>影像上传成功</h4>

        <div className="upload-info-grid">
          <div>
            <span>文件名</span>
            <strong>{uploadResult.filename}</strong>
          </div>

          <div>
            <span>文件大小</span>
            <strong>
              {(uploadResult.size / 1024 / 1024).toFixed(2)} MB
            </strong>
          </div>

          <div>
            <span>波段数量</span>
            <strong>{uploadResult.band_count}</strong>
          </div>

          <div>
            <span>影像尺寸</span>
            <strong>
              {uploadResult.width} × {uploadResult.height}
            </strong>
          </div>

          <div>
            <span>坐标参考系</span>
            <strong>{uploadResult.crs}</strong>
          </div>

          <div>
            <span>数据类型</span>
            <strong>{uploadResult.data_type}</strong>
          </div>
        </div>

        <div className="upload-id">
          上传编号：{uploadResult.upload_id}
        </div>

        <p className="upload-next-hint">
  {segmenting
    ? '模型正在进行农作物分类，请稍候……'
    : selectedResult && uploadResult?.upload_id &&
      selectedResult.startsWith(uploadResult.upload_id)
      ? '农作物分类已完成，结果已加载。'
      : '基本格式检查通过。影像尚未执行模型分类。'}
</p>
      </div>
    )}
    {uploadResult && (
  <div className="segment-action">
    <button
      className="upload-button"
      onClick={handleSegment}
      disabled={segmenting || uploading}
    >
      {segmenting ? '模型正在分类，请稍候...' : '开始农作物分类'}
    </button>

    {segmenting && (
      <p className="segment-progress">
        正在调用 Prithvi 模型进行推理，CPU 环境下请耐心等待。
      </p>
    )}

    {segmentError && (
      <div className="upload-error">{segmentError}</div>
    )}
  </div>
)}
  </div>

            <div className="results-toolbar">
              <div className="results-select-group">
                <label htmlFor="result-select">
                  分类结果文件
                </label>

                <select
                  id="result-select"
                  value={selectedResult}
                  onChange={(e) => setSelectedResult(e.target.value)}
                  disabled={results.length === 0}
                >
                  {results.length === 0 && (
                    <option value="">暂无分类结果</option>
                  )}

                  {results.map((item) => (
                    <option
                      key={item.filename}
                      value={item.filename}
                    >
                      {item.filename}
                    </option>
                  ))}
                </select>
              </div>

              <button
                className="refresh-results"
                onClick={loadResults}
              >
                ↻ 刷新结果
              </button>
            </div>

            <div className="results-content">

              <div className="map-panel">

                <div className="map-panel-header">
                  <div>
                    <h3>农作物分类空间分布</h3>
                    <p>
                      {preview
                        ? `${preview.crs} · ${preview.width} × ${preview.height} 像素`
                        : '等待加载分类结果'}
                    </p>
                  </div>

                  {preview && (
                    <span className="map-status">
                      <span className="status-dot"></span>
                      地图已加载
                    </span>
                  )}
                </div>

                <div className="map-container">

                  {previewLoading && (
                    <div className="map-message">
                      正在加载分类地图……
                    </div>
                  )}

                  {previewError && !previewLoading && (
                    <div className="map-message map-error">
                      {previewError}
                    </div>
                  )}

                  {!previewLoading && !previewError && preview && (
                    <CropMap
                      preview={preview}
                      opacity={opacity}
                    />
                  )}

                  {!previewLoading && !previewError && !preview && (
                    <div className="map-message">
                      暂无可展示的分类结果
                    </div>
                  )}

                </div>

                {preview && (
                  <div className="map-footer">
                    <span>
                      影像范围：
                      {preview.bounds[0][0].toFixed(5)}°,
                      {preview.bounds[0][1].toFixed(5)}°
                      至
                      {preview.bounds[1][0].toFixed(5)}°,
                      {preview.bounds[1][1].toFixed(5)}°
                    </span>

                    <a
                      href={`${API_BASE}/api/results/${encodeURIComponent(selectedResult)}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      下载原始 GeoTIFF ↓
                    </a>
                  </div>
                )}

              </div>

              {/* 右侧控制面板 */}
              <aside className="map-sidebar">

                <div className="control-card">
                  <h3>图层设置</h3>

                  <div className="opacity-header">
                    <label htmlFor="opacity-slider">
                      分类图层透明度
                    </label>

                    <strong>
                      {Math.round(opacity * 100)}%
                    </strong>
                  </div>

                  <input
                    id="opacity-slider"
                    className="opacity-slider"
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={opacity}
                    onChange={(e) => setOpacity(Number(e.target.value))}
                  />

                  <div className="opacity-labels">
                    <span>透明</span>
                    <span>不透明</span>
                  </div>
                </div>
                                {/* 分类统计面板 */}
                <div className="control-card statistics-card">
                  <h3>分类统计</h3>

                  {preview?.statistics ? (
                    <>
                      {/* 总体统计 */}
                      <div className="statistics-overview">
                        <div className="statistic-item">
                          <span>有效分类像元</span>
                          <strong>
                            {preview.statistics.total_pixels.toLocaleString('zh-CN')}
                          </strong>
                        </div>

                        <div className="statistic-item">
                          <span>分类总面积</span>
                          <strong>
                            {preview.statistics.total_area_hectares.toLocaleString('zh-CN')} ha
                          </strong>
                        </div>
                      </div>

                      <div className="statistics-divider"></div>

                      {/* 主要农作物 */}
                      <h4>主要农作物</h4>

                      <div className="crop-statistics-list">
                        {preview.statistics.crop_classes.map((item) => {
                          const maxPercentage = Math.max(
                            ...preview.statistics.crop_classes.map(
                              (crop) => crop.percentage
                            ),
                            1
                          )

                          return (
                            <div
                              className="crop-statistics-item"
                              key={item.class_id}
                            >
                              <div className="crop-statistics-header">
                                <span>{item.name}</span>

                                <strong>
                                  {item.area_hectares.toLocaleString('zh-CN')} ha
                                </strong>
                              </div>

                              <div className="crop-statistics-bar">
                                <div
                                  className="crop-statistics-fill"
                                  style={{
                                    width: `${item.percentage / maxPercentage * 100}%`,
                                  }}
                                />
                              </div>

                              <div className="crop-statistics-footer">
                                <span>
                                  {item.pixel_count.toLocaleString('zh-CN')} 像元
                                </span>

                                <span>{item.percentage}%</span>
                              </div>
                            </div>
                          )
                        })}
                      </div>

                      {/* 农作物合计 */}
                      <div className="crop-total">
                        <span>主要农作物合计面积</span>
                        <strong>
                          {preview.statistics.crop_summary.crop_area_hectares.toLocaleString('zh-CN')} ha
                        </strong>
                      </div>
                    </>
                  ) : (
                    <p className="legend-placeholder">
                      暂无分类统计数据
                    </p>
                  )}
                </div>
                <div className="control-card legend-card">
                  <h3>类别图例</h3>

                  {preview ? (
                    <div className="legend-list">
                      {preview.legend.map((item) => (
                        <div
                          className="legend-item"
                          key={item.class_id}
                        >
                          <span
                            className="legend-color"
                            style={{ backgroundColor: item.color }}
                          />

                          <span className="legend-name">
                            {item.name}
                          </span>

                          <span className="legend-id">
                            {item.class_id}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="legend-placeholder">
                      加载分类结果后显示类别图例
                    </p>
                  )}
                </div>

                <div className="control-card data-note">
                  <h3>数据说明</h3>

                  <p>
                    当前展示的是模型输出的13类地物语义分类结果。
                  </p>

                  <p>
                    分类图层使用重投影后的 PNG 进行可视化，原始 GeoTIFF 保留空间参考信息。
                  </p>

                  <p>
                    像元分类不等于独立田块识别，也不能直接解释为田块数量。
                  </p>
                </div>

              </aside>
            </div>

          </section>
        )}

      </main>
    </div>
  )
}

export default App
