# Feature 10: looking through the camera

The owner asked on 27 December 2026 for what Jarvis can do in the films. One of these powers is seeing. The screen was there already (`look_at_screen`), so this adds what is in front of the PC.

## What the owner gets

"What am I holding?" "How do I look in this shirt?" "Read this letter" (held up). "मेरे हाथ में क्या है?" Jarvis takes one picture, looks at it and answers. The light of the camera shows when it is on, which is for about two seconds.

- One picture for one question. Nothing is filmed, nothing is watched all the time, and nothing is kept on the PC.
- It asks first, unless the owner has just asked for it in their own words, or nothing by others is in the conversation. "Look at this page" isn't meant for the camera and doesn't count.
- Jarvis doesn't say from a face who somebody is. Claude doesn't do that either.

## How

`jarvis/pc/camera.py` uses the ffmpeg of `imageio-ffmpeg`, which came with the videos (FEATURE-WEB), through DirectShow. So there is no new package.

1. `ConsentStore\webcam` in the registry: does Windows let desktop apps use the camera? If not, nothing is started, and Jarvis says where to change it.
2. `-list_devices`: the first camera that is a device (`@device_pnp_`), before programs that pretend to be one. Its second name is used, because a colon in the first one means something to ffmpeg.
3. `-list_options`: the largest size up to 1920 x 1080 with at least 5 pictures a second. Small cameras offer more, but only blow up what they see.
4. The picture of the moment 1.5 seconds after the start, because the first ones are dark. If it doesn't work in that size, once more without a size.
5. The file lies in a folder of its own under `data\work`, is read, and is deleted with the folder.

Neither 1, 2 nor 3 switches the camera on.

## Texts

| What | English | Hindi |
|---|---|---|
| The question | I'd need to look through the camera for that. Shall I? | इसके लिए कैमरे से देखना होगा। देखूँ? |
| On the card | The camera is on for about two seconds. One picture is sent to Anthropic, and none is kept here. | |

## Tests

`tests/test_camera.py`. ffmpeg runs for real, with a drawn picture in place of the camera. No test switches a real camera on, and none has been switched on while this was built: the first real picture is the owner's.

On this laptop there is a "USB 2.0 Camera" with 1600 x 1200, 1280 x 720 and smaller sizes, and Windows allows it.
