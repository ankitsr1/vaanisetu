import 'dart:typed_data';

import 'package:web_socket_channel/web_socket_channel.dart';

import 's2s_ws_client.dart';

/// Live WebSocketChannel adapter connecting S2SWebSocketClient to wss://.../v1/s2s/stream.
class WebSocketChannelTransport implements S2STransport {
  WebSocketChannelTransport.connect(Uri uri)
      : _channel = WebSocketChannel.connect(uri);

  final WebSocketChannel _channel;

  @override
  Stream<dynamic> get incomingMessages => _channel.stream;

  @override
  void sendText(String jsonText) {
    _channel.sink.add(jsonText);
  }

  @override
  void sendBinary(Uint8List pcm16Bytes) {
    _channel.sink.add(pcm16Bytes);
  }

  @override
  Future<void> close() => _channel.sink.close();
}
