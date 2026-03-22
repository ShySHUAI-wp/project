import socket
import time
import threading

# 全局退出标志，用于安全终止子线程
exit_flag = False
# 四次握手状态标志
waiting_for_ack = False
# 服务端配置
HOST, PORT = "localhost", 9020
# 客户端配置
CONNECT_DELAY = 3       # 启动后延迟3秒开始连接服务端
RETRY_INTERVAL = 0.1    # 重连间隔/通信轮询间隔
MAX_RETRY_TIMES = 300   # 最大连接重试次数
BUFFER_SIZE = 4096      # 扩大缓冲区，避免大消息截断
DELIMITER = b"\n"       # 消息分隔符（与服务端保持一致）

# Socket 连接对象
sock = None


def recv_thread(sock: socket.socket):
    """
    子线程：持续接收服务端消息，按分隔符解析，解决TCP粘包问题
    处理所有服务端推送的消息：状态、指令响应、录制完成信号
    """
    global exit_flag, waiting_for_ack
    # 缓存未解析完的数据流，解决半包问题
    buffer = b""
    while not exit_flag:
        try:
            sock.settimeout(0.5)
            data = sock.recv(BUFFER_SIZE)
            if not data:
                print("\n[错误] 服务端断开连接")
                exit_flag = True
                break

            # 追加到缓存区，按分隔符拆分完整消息
            buffer += data
            while DELIMITER in buffer:
                # 拆分出第一条完整消息
                msg, buffer = buffer.split(DELIMITER, 1)
                msg_str = msg.decode("utf-8").strip()
                if not msg_str:
                    continue

                # 打印服务端消息
                print(f"\n[服务端消息] {msg_str}")

                # 处理四次握手：收到后端的 ACK
                if waiting_for_ack and msg_str.startswith("ack|"):
                    print("\n[四次握手 2/4] 收到后端 ACK，发送前端 ACK...")
                    try:
                        # 发送第二个 ACK
                        sock.sendall(b"ack\n")
                        print("[四次握手 3/4] 前端 ACK 已发送")
                        print("[四次握手 4/4] 等待后端接收，客户端即将退出...")
                        time.sleep(0.5)  # 给后端一点时间接收
                        exit_flag = True
                        break
                    except Exception as e:
                        print(f"\n[错误] 发送 ACK 失败: {e}")
                        exit_flag = True
                        break

                # 录制完成指令，主动退出
                if "record_finish" in msg_str:
                    print("\n[信息] 收到录制完成指令，客户端即将退出")
                    exit_flag = True
                    break

                # 状态消息专属提示
                if msg_str.startswith("ready|"):
                    parts = dict(p.split(":") for p in msg_str.split("|")[1:] if ":" in p)
                    current = parts.get("current", "?")
                    total = parts.get("total", "?")
                    print(f"\n[服务端就绪] Episode {current}/{total} 准备好了")
                    print(f">>> 输入 begin 开始采集，或 stop/cancel/quit 终止 <<<")

                elif msg_str.startswith("progress|"):
                    parts = dict(p.split(":") for p in msg_str.split("|")[1:] if ":" in p)
                    current = parts.get("current", "?")
                    total = parts.get("total", "?")
                    remaining = parts.get("remaining", "?")
                    print(f"\r[录制中] {current}s / {total}s (剩余 {remaining}s)    ", end="", flush=True)

                elif msg_str == "saving_start":
                    print(f"\n[保存中] 正在保存 episode 数据...")

                elif msg_str == "saving_complete":
                    print(f"[保存完成] episode 数据已保存")

                elif msg_str == "resetting":
                    print(f"\n[回正阶段] 请操控遥操设备将机器人移回初始位置")
                    print(f">>> 输入 reset_done 完成回正 <<<")

            # 重新打印输入提示符
            if not exit_flag and not waiting_for_ack:
                print("> ", end="", flush=True)

        except socket.timeout:
            continue
        except Exception as e:
            if not exit_flag:
                print(f"\n[接收异常] {str(e)}")
                exit_flag = True
            break


def send_command(cmd: str):
    """发送命令到服务端"""
    global sock, exit_flag, waiting_for_ack

    if not sock:
        print("[错误] Socket 未连接")
        return False

    try:
        # 特殊处理退出命令（stop/cancel/quit）- 启动四次握手
        if cmd in ["stop", "cancel", "quit"]:
            print(f"\n[四次握手 1/4] 发送退出命令: {cmd}")
            sock.sendall(f"{cmd}\n".encode("utf-8"))
            waiting_for_ack = True
            print("[四次握手] 等待后端 ACK...")
            return True

        # 特殊处理开始录制命令（start/begin）- 提示用户不要移动
        if cmd in ["start", "begin"]:
            print(f"\n[发送] {cmd}")
            print("=" * 60)
            print("⏰ 录制即将开始！")
            print("⚠️  请在接下来的 2.5 秒内保持机械臂静止，不要移动！")
            print("   （系统正在执行安全启动，机械臂将缓慢移动到初始位置）")
            print("=" * 60)
            sock.sendall(f"{cmd}\n".encode("utf-8"))
            return True

        # 普通命令直接发送
        sock.sendall(f"{cmd}\n".encode("utf-8"))
        print(f"[发送] {cmd}")
        return True

    except Exception as e:
        print(f"\n[发送异常] {str(e)}")
        exit_flag = True
        return False


def print_help():
    print("""
可用指令:
  start/begin - 开始录制当前 episode（两者等效）
  next        - 提前结束当前 episode，保存并进入下一轮（exit_early）
  rerecord    - 丢弃当前 episode，重新录制
  reset_done  - 回正完成（在回正阶段使用）
  stop        - 停止全部录制并保存已完成的数据（触发四次握手）
  cancel      - 强制终止进程，不保存（触发四次握手）
  help        - 显示帮助
  quit        - 退出（触发四次握手）

交互流程:
  连接 -> [等待 ready] -> start/begin -> [录制中 - 首帧缓慢启动]
    -> next/rerecord -> [保存/丢弃] -> [回正阶段] -> reset_done
    -> [等待 ready] -> start/begin -> ...
  stop/cancel/quit: 触发四次握手安全退出

注意:
  - start/begin 在录制首帧会缓慢启动（安全接口）
  - 回正阶段无缓慢启动，避免卡顿
""")


def create_socket_client():
    global exit_flag, sock
    exit_flag = False

    print(f"=== Socket 客户端启动 ===")
    print(f"目标服务端: {HOST}:{PORT}")
    print(f"等待 {CONNECT_DELAY} 秒后开始连接...\n")
    time.sleep(CONNECT_DELAY)

    retry_count = 0
    while retry_count < MAX_RETRY_TIMES and not exit_flag:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2.0)
            sock.connect((HOST, PORT))
            print(f"✓ 成功连接到服务端 {HOST}:{PORT}，共重试 {retry_count} 次\n")
            break
        except Exception as e:
            retry_count += 1
            print(f"× 连接失败 ({retry_count}/{MAX_RETRY_TIMES}): {str(e)}，{RETRY_INTERVAL}秒后重试...")
            time.sleep(RETRY_INTERVAL)
            if sock:
                sock.close()
                sock = None
    else:
        if not exit_flag:
            print(f"\n✗ 达到最大重试次数 {MAX_RETRY_TIMES}，连接失败，客户端退出")
        return

    try:
        # 启动接收线程
        thread = threading.Thread(target=recv_thread, args=(sock,), daemon=True)
        thread.start()

        print_help()
        print("> ", end="", flush=True)

        # 主线程处理用户输入
        while not exit_flag:
            try:
                cmd = input().strip().lower()
                if not cmd:
                    print("> ", end="", flush=True)
                    continue

                # 处理别名
                if cmd == "next":
                    cmd = "exit_early"

                # 发送命令
                send_command(cmd)

                # 如果是退出命令，等待四次握手完成
                if cmd in ["stop", "cancel", "quit"]:
                    # 等待接收线程完成四次握手
                    time.sleep(2)
                    break

            except EOFError:
                exit_flag = True
                break
            except KeyboardInterrupt:
                print("\n\n[中断] 执行四次握手退出...")
                send_command("quit")
                time.sleep(2)
                exit_flag = True
                break
            except Exception as e:
                if not exit_flag:
                    print(f"\n[异常] {str(e)}")
                    exit_flag = True
                break

        # 等待接收线程结束
        thread.join(timeout=2)

    finally:
        if sock and sock.fileno() != -1:
            try:
                sock.close()
            except:
                pass
        print("\n[信息] 客户端已关闭连接")


if __name__ == "__main__":
    create_socket_client()
