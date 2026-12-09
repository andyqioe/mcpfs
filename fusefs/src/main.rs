mod fs;

use std::ffi::OsString;
use std::path::Path;
use std::process::{Command, ExitCode};
use std::sync::Arc;

use anyhow::{Context, Result, ensure};
use fuser::{MountOption, Session};
use mcpfs_vfs::{Vfs, parse_mount};
use nix::errno::Errno;
use nix::mount::{MntFlags, umount2};
use tokio::runtime::Runtime;
use tokio::signal::unix::{Signal, SignalKind, signal};
use tokio::sync::oneshot;

const USAGE: &str = "\
mcpfs-fusefs mount SERVER_URI MOUNTPOINT [--resource URI]... [--request-timeout SECONDS] [-- PROGRAM ARG...]
mcpfs-fusefs mount MOUNTPOINT [--allow-partial-mount] --server NAME URI [--resource URI]... [--bearer-token-env VAR] [--request-timeout SECONDS] [--command PROGRAM ARG...] [--server NAME URI ...]...

In a named mount, --command consumes arguments up to the next --server.
SIGTERM, SIGINT, and SIGHUP unmount the filesystem and stop the servers.";

/// The signals that make mcpfs unmount and exit: SIGTERM, SIGINT, and SIGHUP.
struct StopSignals {
    terminate: Signal,
    interrupt: Signal,
    hangup: Signal,
}

impl StopSignals {
    /// Replaces the default action of the signals, which kills mcpfs and leaves a dead mount.
    fn listen() -> std::io::Result<Self> {
        Ok(Self {
            terminate: signal(SignalKind::terminate())?,
            interrupt: signal(SignalKind::interrupt())?,
            hangup: signal(SignalKind::hangup())?,
        })
    }

    /// Runs `task` to completion, or returns `None` when a stop signal comes first.
    async fn race<T>(&mut self, task: impl Future<Output = T>) -> Option<T> {
        tokio::select! {
            output = task => Some(output),
            _ = self.terminate.recv() => None,
            _ = self.interrupt.recv() => None,
            _ = self.hangup.recv() => None,
        }
    }
}

fn mount(args: &[OsString]) -> Result<bool> {
    let (mountpoint, servers, options) = parse_mount(args)?;
    ensure!(
        mountpoint.is_dir(),
        "mountpoint must be an existing directory"
    );
    let mountpoint = mountpoint.canonicalize()?;
    let rt = Runtime::new()?;
    let helper = std::env::current_exe()?;
    // Listen before the servers start: a stop during startup then drops the
    // startup, which kills the stdio servers that it started.
    let mut stop = rt.block_on(async { StopSignals::listen() })?;
    let connect = Vfs::connect(servers, &helper, None, options);
    let Some(connected) = rt.block_on(stop.race(connect)) else {
        return Ok(true);
    };
    let (vfs, sessions) = connected?;
    let served = serve(&rt, &mut stop, vfs, &mountpoint);
    let stopped = rt.block_on(sessions.shutdown());
    served?;
    stopped?;
    Ok(true)
}

/// Mounts the filesystem and serves it until an unmount or a stop signal.
fn serve(rt: &Runtime, stop: &mut StopSignals, vfs: Arc<Vfs>, mountpoint: &Path) -> Result<()> {
    let options = [
        MountOption::FSName("mcpfs".into()),
        MountOption::RO,
        MountOption::DefaultPermissions,
        MountOption::NoDev,
        MountOption::NoSuid,
        MountOption::Exec,
    ];
    let filesystem = fs::Mount::new(vfs, rt.handle().clone());
    let mut session =
        Session::new(filesystem, mountpoint, &options).context("mounting FUSE filesystem")?;
    eprintln!("mcpfs-fusefs: mounted at {}", mountpoint.display());
    let (done_tx, done_rx) = oneshot::channel();
    std::thread::spawn(move || {
        let _ = done_tx.send(session.run());
    });
    let Some(ended) = rt.block_on(stop.race(done_rx)) else {
        return detach(mountpoint);
    };
    ended
        .context("the FUSE session thread panicked")?
        .context("serving FUSE requests")
}

/// Unmounts at once, also while a process still uses the mount.
///
/// fuser's own unmount does not detach a busy mount when mcpfs runs as root.
fn detach(mountpoint: &Path) -> Result<()> {
    let detached = umount2(mountpoint, MntFlags::MNT_DETACH);
    // Only root can call umount2. Other users go through the setuid fusermount3.
    if detached != Err(Errno::EPERM) {
        return detached.context("unmounting FUSE filesystem");
    }
    let status = Command::new("fusermount3")
        .args(["-u", "-z", "--"])
        .arg(mountpoint)
        .status()
        .context("running fusermount3")?;
    ensure!(
        status.success(),
        "fusermount3 cannot unmount {}",
        mountpoint.display()
    );
    Ok(())
}

fn run() -> Result<bool> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    match args.as_slice() {
        [op, rest @ ..] if op == "mount" => mount(rest),
        [flag] if flag == "--help" || flag == "-h" => {
            println!("{USAGE}");
            Ok(true)
        }
        _ => mcpfs::run_helper(&args),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::FAILURE,
        Err(e) => {
            eprintln!("mcpfs-fusefs: {e:#}");
            ExitCode::FAILURE
        }
    }
}
