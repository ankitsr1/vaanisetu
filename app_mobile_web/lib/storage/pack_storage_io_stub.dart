import 'pack_manager.dart';

PackStorageIo createPlatformPackStorageIo({String? overrideRootPath}) {
  return InMemoryPackStorageIo();
}
